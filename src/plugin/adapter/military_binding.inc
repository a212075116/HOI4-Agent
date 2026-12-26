bool CancelBindings();
bool CombatMembershipBindings();
bool CombatMembershipRead(uintptr_t unit,unsigned& count);
bool CancelStatus(uintptr_t unit,bool& can,unsigned& combats,bool& retreat);
struct MilitaryUnit {uint64_t id=0;unsigned province=0,destination=0;long long strength=0,organization=0;bool readiness=false,cancellation=false,canCancel=false,retreat=false,combatKnown=false;unsigned combats=0,action=0;TacticalMovement movement;};
struct MilitaryView {ResearchView own;std::vector<MilitaryUnit> units;bool readiness=false,warAvailable=false,capitulationAvailable=false;int atWar=0,capitulated=0;};
bool UnitLogisticsBindings();
bool UnitAttritionBindings();
void UnitLogisticsJson(FILE* file,const MilitaryView& own,const MilitaryUnit& row,bool bindingsReady,bool attritionReady);
bool UnitLogisticsSignature(const MilitaryView& own,uint64_t& hash);
bool ExerciseBindings();
void DivisionCatalog(FILE*);
void ArmyAssignmentCatalog(FILE*,const MilitaryView&);
bool ArmyAssignmentSignature(const MilitaryView&,uint64_t&);
bool ArmyLeaderSignature(const MilitaryView&,uint64_t&);
bool FrontlineSignature(const MilitaryView&,uint64_t&);
void ExerciseUnitJson(FILE* file,const MilitaryView& own,const MilitaryUnit& row,bool bindingsReady);
bool ExerciseSignature(const MilitaryView& own,uint64_t& hash);
bool MilitaryRead(MilitaryView& view){
    if(!AgentVersionOld(g_sha.c_str()) && !AgentVersionNew(g_sha.c_str()))return false;
    DWORD army=0,province=0,country=0;
    DWORD witness=AgentVersionNew(g_sha.c_str())?A1194(0x721130):0x6d95e0;
    if(!ResearchCurrent(view.own)||!ResearchType(army,".?AVCArmy@@")||!ResearchType(province,".?AVCProvince@@")||!ResearchType(country,".?AVCCountry@@")||!ResearchObject(view.own.owner,country)||!TimeCode(witness))return false;
    if(AgentVersionNew(g_sha.c_str()) && (army!=A1194(0x29d6d98) || province!=A1194(0x29ee358) || country!=A1194(0x2864730)))return false;
    const BYTE countWitness[]={0x48,0x63,0xb9,0x9c,0x02,0,0};
    const BYTE vectorWitness[]={0x48,0x8b,0x86,0x90,0x02,0,0};
    const BYTE* countCode=FileAt(witness+0x15,sizeof(countWitness));const BYTE* vectorCode=FileAt(witness+0x30,sizeof(vectorWitness));
    if(!countCode||!vectorCode||memcmp(countCode,countWitness,sizeof(countWitness))||memcmp(vectorCode,vectorWitness,sizeof(vectorWitness)))return false;
    bool cancellation=CancelBindings(),membership=CombatMembershipBindings();bool tactical=TacticalBindings();view.readiness=ReadinessBindings();view.warAvailable=WarContextRead(view.own.owner,view.atWar);view.capitulationAvailable=CapitulationRead(view.own.owner,view.capitulated);
    uintptr_t items=0;unsigned count=0;if(!Ptr((void*)(view.own.owner+0x290),items)||!Read((void*)(view.own.owner+0x29c),&count,4)||count>4096)return false;
    for(unsigned i=0;i<count;++i){uintptr_t unit=0,place=0;unsigned owner=0,controller=0,placeId=0;MilitaryUnit out;
        if(!Ptr((void*)(items+i*8),unit)||!ResearchObject(unit,army)||!Read((void*)(unit+0x1d8),&owner,4)||!Read((void*)(unit+0x1e0),&controller,4))return false;
        if(owner!=view.own.country||controller!=view.own.country)continue;
        if(!Read((void*)(unit+0x18),&out.id,8)||!out.id||!Ptr((void*)(unit+0x1f0),place)||!ResearchObject(place,province)||!Read((void*)(place+0xa4),&placeId,4)||!placeId||placeId>100000)return false;
        out.province=placeId;
        if(membership)out.combatKnown=CombatMembershipRead(unit,out.combats);
        if(cancellation)out.cancellation=CancelStatus(unit,out.canCancel,out.combats,out.retreat);
        if(view.readiness)out.readiness=ReadinessRead(unit,out.strength,out.organization);
        uintptr_t path=0;unsigned pathCount=0;if(!Ptr((void*)(unit+0x200),path)||!Read((void*)(unit+0x20c),&pathCount,4)||pathCount>4096)return false;
        if(pathCount&&!Read((void*)(path+(pathCount-1)*4),&out.destination,4))return false;
        if(tactical) {
            out.action=TacticalAction(unit);
            if(pathCount && Read((void*)path,&out.movement.next,4)) {
                uintptr_t provinces=0,next=0;int provincesCount=0;
                if(Ptr((void*)(view.own.state+0x2b0),provinces) && Read((void*)(view.own.state+0x2bc),&provincesCount,4) && provincesCount>0 && provincesCount<=100000 &&
                   out.movement.next>0 && out.movement.next<(unsigned)provincesCount &&
                   Ptr((void*)(provinces+out.movement.next*8),next) && ResearchObject(next,province) &&
                   Read((void*)(unit+0x240),&out.movement.progress,8) && out.movement.progress>=0)
                    TacticalEdge(unit,place,next,out.movement);
            }
        }
        for(const auto& previous:view.units)if(previous.id==out.id)return false;
        view.units.push_back(out);
    }return true;
}
uintptr_t MilitaryUnitAddress(const MilitaryView& view,uint64_t id) {
    uintptr_t items=0,unit=0;unsigned count=0;uint64_t found=0;
    if(!Ptr((void*)(view.own.owner+0x290),items) || !Read((void*)(view.own.owner+0x29c),&count,4) || count>4096 || !count)return 0;
    struct UnitAddrSlot{uint64_t id;unsigned idx;unsigned stamp;};
    struct UnitAddrCache{uintptr_t owner,items;unsigned count,gen;uint64_t scopeEpoch;UnitAddrSlot slots[8192];};
    thread_local UnitAddrCache cache{};
    constexpr unsigned kMask=8191u;
    if(t_readCache.depth>0 && cache.gen!=0 && cache.scopeEpoch==t_readCache.epoch &&
       cache.owner==view.own.owner && cache.items==items && cache.count==count) {
        unsigned h=(unsigned)((id^(id>>33))*0xff51afd7ed558ccduLL)&kMask;
        bool miss=false;
        for(unsigned step=0;step<8192;++step) {
            const UnitAddrSlot& s=cache.slots[(h+step)&kMask];
            if(s.stamp!=cache.gen) {miss=true;break;}
            if(s.id==id) {
                if(s.idx<count && Ptr((void*)(items+s.idx*8),unit) && Read((void*)(unit+0x18),&found,8) && found==id)return unit;
                break;
            }
        }
        if(miss)return 0;
    }
    cache.owner=view.own.owner;cache.items=items;cache.count=count;
    cache.scopeEpoch=t_readCache.depth>0?t_readCache.epoch:0;
    if(++cache.gen==0){memset(cache.slots,0,sizeof(cache.slots));cache.gen=1;}
    uintptr_t matched=0;
    for(unsigned i=0;i<count;++i) {
        if(!Ptr((void*)(items+i*8),unit) || !Read((void*)(unit+0x18),&found,8))continue;
        unsigned h=(unsigned)((found^(found>>33))*0xff51afd7ed558ccduLL)&kMask;
        for(unsigned step=0;step<8192;++step) {
            UnitAddrSlot& s=cache.slots[(h+step)&kMask];
            if(s.stamp!=cache.gen || s.id==found){s.id=found;s.idx=i;s.stamp=cache.gen;break;}
        }
        if(found==id)matched=unit;
    }
    return matched;
}
uint64_t MilitaryHash(const MilitaryView& view){uint64_t hash=1469598103934665603ull;auto add=[&](uint64_t x){hash^=x;hash*=1099511628211ull;};add(view.own.country);add(view.units.size());for(const auto& u:view.units){add(u.id);add(u.province);add(u.destination);add(u.action);add(u.movement.available);if(u.movement.available){add(u.movement.progress);add(u.movement.required);add(u.movement.rate);add(u.movement.next);}add(u.combatKnown);if(u.combatKnown)add(u.combats);add(u.cancellation);if(u.cancellation){add(u.canCancel);add(u.combats);add(u.retreat);}add(u.readiness);if(u.readiness){add(u.strength);add(u.organization);}}add(view.warAvailable);if(view.warAvailable)add(view.atWar);add(view.capitulationAvailable);if(view.capitulationAvailable)add(view.capitulated);return hash;}
bool OrdinaryBindings();
bool OrdinaryEnemy(const MilitaryView& view,unsigned target,bool& enemy);
bool OrdinaryOptionsJson(FILE* file,const MilitaryView& view);
bool NeighborSignature(const MilitaryView& view,uint64_t& hash);
bool MilitaryNeighborsJson(FILE* file,const MilitaryView& view);
bool SupplyNodesSignature(const MilitaryView&,uint64_t&);
void SupplyNodesJson(FILE*,const MilitaryView&);
bool CombatContextSignature(const MilitaryView&,uint64_t&);
void CombatContextJson(FILE*,const MilitaryView&);
bool MilitarySignatureFromView(const MilitaryView& view,uint64_t& out){if(!NeighborSignature(view,out))return false;uint64_t training=out;bool available=TrainingSignature(training);out=available?training:(out^0x545241494eull)*1099511628211ull;uint64_t exercise=out;if(ExerciseSignature(view,exercise))out=exercise;uint64_t assignment=out;if(ArmyAssignmentSignature(view,assignment))out=assignment;uint64_t leaders=out;if(ArmyLeaderSignature(view,leaders))out=leaders;uint64_t fronts=out;if(FrontlineSignature(view,fronts))out=fronts;uint64_t combat=out;if(CombatContextSignature(view,combat))out=combat;uint64_t nodes=out;if(SupplyNodesSignature(view,nodes))out=nodes;uint64_t logistics=out;if(UnitLogisticsSignature(view,logistics))out=logistics;uint64_t air=out;if(AirSignature(air))out=air;uint64_t navy=out;if(NavySignature(navy))out=navy;return true;}
bool MilitarySignature(uint64_t& out){MilitaryView view;return MilitaryRead(view)&&MilitarySignatureFromView(view,out);}
bool MovementBindings();
bool MilitaryJson(const char* path){MilitaryView view;uint64_t before=0,after=0;if(!MilitaryRead(view)||!MilitarySignatureFromView(view,before))return false;FILE* file=nullptr;if(fopen_s(&file,path,"wb")||!file)return false;
    fprintf(file,"{\"military_context_version\":%u,\"country_id\":%u,\"scope\":\"own_country_owned_and_controlled_land_divisions\",\"units\":[",NATIVE_AGENT_MILITARY_CONTEXT_VERSION,view.own.country);
    // Batch-local validation only; the final signature rechecks independently.
    const bool exerciseReady=ExerciseBindings(),logisticsReady=UnitLogisticsBindings(),attritionReady=UnitAttritionBindings();
    for(size_t i=0;i<view.units.size();++i){const auto& u=view.units[i];fprintf(file,"%s{\"id\":\"%016llx\",\"province\":%u,\"destination\":%u",i?",":"",(unsigned long long)u.id,u.province,u.destination);
        if(u.readiness)fprintf(file,",\"readiness\":{\"available\":true,\"strength_ratio_raw\":%lld,\"organization_ratio_raw\":%lld}",u.strength,u.organization);
        else fprintf(file,",\"readiness\":{\"available\":false,\"reason\":\"NATIVE_READINESS_UNAVAILABLE\"}");
        if(u.combatKnown)fprintf(file,",\"combat\":{\"available\":true,\"memberships\":%u}",u.combats);
        else fprintf(file,",\"combat\":{\"available\":false,\"reason\":\"COMBAT_MEMBERSHIP_UNAVAILABLE\"}");
        if(u.cancellation)fprintf(file,",\"cancel\":{\"available\":true,\"legal\":%s,\"combat_memberships\":%u,\"combat_retreat_allowed\":%s}",u.canCancel&&(u.destination||u.combats)?"true":"false",u.combats,u.retreat?"true":"false");
        else fprintf(file,",\"cancel\":{\"available\":false,\"reason\":\"CANCEL_BINDING_OR_COMBAT_TYPE_UNAVAILABLE\"}");
        if(u.action)fprintf(file,",\"action\":{\"available\":true,\"code\":%u,\"label\":\"%s\"}",u.action,TacticalActionLabel(u.action));
        else fprintf(file,",\"action\":{\"available\":false,\"reason\":\"NATIVE_ACTION_UNAVAILABLE\"}");
        fprintf(file,",\"movement\":");TacticalMovementJson(file,u.movement);
        ExerciseUnitJson(file,view,u,exerciseReady);UnitLogisticsJson(file,view,u,logisticsReady,attritionReady);fputc('}',file);}
    fprintf(file,"],\"readiness_ratio_scale\":100000,\"supply\":{\"available\":false,\"reason\":\"FULL_SUPPLY_NETWORK_UNVERIFIED_SEE_UNIT_LOGISTICS\"},\"war_context\":{");
    if(view.warAvailable)fprintf(file,"\"available\":true,\"at_war\":%s",view.atWar?"true":"false");
    else fprintf(file,"\"available\":false,\"reason\":\"WAR_BINDING_UNAVAILABLE\"");
    fprintf(file,",\"opponents_available\":false,\"attack_orders_available\":%s,\"capitulation\":{",OrdinaryBindings()?"true":"false");
    if(view.capitulationAvailable)fprintf(file,"\"available\":true,\"has_capitulated\":%s,\"scope\":\"original_country_has_capitulated_trigger\"",view.capitulated?"true":"false");
    else fprintf(file,"\"available\":false,\"reason\":\"CAPITULATION_BINDING_UNAVAILABLE\"");
    fprintf(file,"}}");if(!MilitaryNeighborsJson(file,view)||!OrdinaryOptionsJson(file,view)){fclose(file);return false;}
    DivisionCatalog(file);
    ArmyAssignmentCatalog(file,view);TrainingJson(file);
    fprintf(file,",\"air\":");AirJson(file);fprintf(file,",\"navy\":");NavyJson(file);
    CombatContextJson(file,view);SupplyNodesJson(file,view);
    fprintf(file,",\"orders_available\":%s,\"orders_reason\":\"%s\"}",MovementBindings()?"true":"false",MovementBindings()?"NORMAL_NATIVE_REDEPLOY":"NATIVE_BINDING_UNAVAILABLE");bool ok=fclose(file)==0;return ok&&MilitarySignature(after)&&after==before;
}

#include "wait_watch_policy.h"
struct WaitTerritoryRow {uintptr_t place;unsigned id;};
static std::vector<WaitTerritoryRow> g_waitTerritoryOwn;
static unsigned g_waitTerritoryCountry=0;
static unsigned g_waitLostProvince=0;
static DWORD g_waitProvType=0;
bool WaitPrepareFiltered(unsigned flags,const unsigned* states,unsigned stateCount,int filterActive) {
    g_waitTerritoryOwn.clear();g_waitTerritoryCountry=0;g_waitLostProvince=0;g_waitProvType=0;
    if(!(flags&AW_FLAG_TERRITORY_LOSS))return true;
    MilitaryView mv;uintptr_t items=0;unsigned count=0;DWORD provType=0,stateType=0;
    if(!NeighborBindings()||!MilitaryRead(mv)||!ResearchType(provType,".?AVCProvince@@")||!ResearchType(stateType,".?AVCState@@"))return false;
    if(!Read((void*)(mv.own.state+0x2bc),&count,4)||count<2||count>100000||!Ptr((void*)(mv.own.state+0x2b0),items))return false;
    std::vector<unsigned> allowed;
    if(filterActive && states && stateCount) {
        allowed.assign(states,states+stateCount);
        std::sort(allowed.begin(),allowed.end());
    }
    for(unsigned id=1;id<count;++id) {
        uintptr_t place=0,stateObj=0;unsigned ctrl=0;
        if(!Ptr((void*)(items+(size_t)id*8),place)||!place||!ResearchObject(place,provType))continue;
        if(!Ptr((void*)(place+0xc0),stateObj)||!stateObj||!ResearchObject(stateObj,stateType))continue;
        if(filterActive) {
            unsigned st=0;
            if(!Read((void*)(stateObj+0x58),&st,4) || !std::binary_search(allowed.begin(),allowed.end(),st))continue;
        }
        if(Read((void*)(place+0x188),&ctrl,4)&&ctrl==mv.own.country)g_waitTerritoryOwn.push_back({place,id});
    }
    g_waitTerritoryCountry=mv.own.country;g_waitProvType=provType;return true;
}
bool WaitPrepare(unsigned flags) {
    return WaitPrepareFiltered(flags,nullptr,0,0);
}
unsigned WaitLostProvince() {return g_waitLostProvince;}
void WaitCatalogJson(FILE* file) {
    bool org=g_hourObserverReady&&ReadinessBindings(),combat=g_hourObserverReady&&CombatMembershipBindings(),terr=g_hourObserverReady&&NeighborBindings();
    fprintf(file,",\"time_wait\":{\"available\":%s,\"capability_catalog_version\":1,\"config_version\":1,\"max_watches\":128,\"max_hours\":720,\"unit_watch_conditions_available\":%s,\"unit_organization_watch_available\":%s,\"unit_combat_watch_available\":%s,\"unit_unavailable_reason_available\":%s,\"territory_loss_watch_available\":%s,\"supported_actions\":[%s]}",g_hourObserverReady?"true":"false",(org&&combat)?"true":"false",org?"true":"false",combat?"true":"false",g_hourObserverReady?"true":"false",terr?"true":"false",g_hourObserverReady?"\"time.wait\"":"");
}
int WaitCheck(unsigned flags,const NativeWaitWatch* watches,unsigned count,unsigned long long* unit) {
    ResearchView own;unsigned mask=0;if(unit)*unit=0;
    if(flags>15 || count>128 || !g_hourObserverReady || !TimeAlarmBindings() || !ResearchCurrent(own))return -1;
    if(flags&1) {if(!own.count)return -1;for(unsigned i=0;i<own.count;++i){uintptr_t slot=0,active=0;if(!ResearchSlot(own,i,slot,active))return -1;if(!active)mask|=1;}}
    if(flags&2) {FocusView focus;if(!FocusCurrent(focus)||focus.own.country!=own.country)return -1;if(!focus.current)mask|=2;}
    if(flags&4) {int events=EventsPending();if(events<0)return -1;if(events)mask|=4;}
    if(count) {
        uintptr_t items=0;unsigned n=0;DWORD army=0;
        bool org=ReadinessBindings(),combat=CombatMembershipBindings();
        if(!ResearchType(army,".?AVCArmy@@") || !Ptr((void*)(own.owner+0x290),items)||!Read((void*)(own.owner+0x29c),&n,4)||n>4096)return -1;
        for(unsigned k=0;k<count;++k) {
            if(!WaitWatchSupported(org,combat,watches[k]))return -1;
            uintptr_t found=0;for(unsigned i=0;i<n;++i){uintptr_t item=0;uint64_t id=0;if(!Ptr((void*)(items+i*8),item)||!ResearchObject(item,army)||!Read((void*)(item+0x18),&id,8))return -1;if(id==watches[k].unit){if(found)return -1;found=item;}}
            if(!found){if(unit)*unit=watches[k].unit;return (int)((mask&7)|AW_REASON_UNIT_UNAVAILABLE);}
            unsigned owner=0,controller=0;if(!Read((void*)(found+0x1d8),&owner,4)||!Read((void*)(found+0x1e0),&controller,4))return -1;
            if(owner!=own.country||controller!=own.country){if(unit)*unit=watches[k].unit;return (int)((mask&7)|AW_REASON_UNIT_UNAVAILABLE);}
            unsigned reason=0;if(watches[k].combat){unsigned combats=0;if(!CombatMembershipRead(found,combats))return -1;if(combats)reason|=8;}
            if(watches[k].organization!=AW_NO_ORG){long long strength=0,org=0;if(!ReadinessRead(found,strength,org))return -1;if(org<(long long)watches[k].organization)reason|=16;}
            if(reason&&unit&&!*unit)*unit=watches[k].unit;mask|=reason;
        }
    }
    if(flags&AW_FLAG_TERRITORY_LOSS) {
        if(!g_waitTerritoryCountry || g_waitTerritoryCountry!=own.country || !g_waitProvType)return -1;
        for(const auto& row:g_waitTerritoryOwn) {
            uintptr_t place=row.place;unsigned ctrl=0;
            if(!ResearchObject(place,g_waitProvType) || !Read((void*)(place+0x188),&ctrl,4))return -1;
            if(ctrl && ctrl!=g_waitTerritoryCountry) {g_waitLostProvince=row.id;mask|=AW_REASON_TERRITORY_LOST;break;}
        }
    }
    return (int)mask;
}

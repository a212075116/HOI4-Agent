struct EventRow {unsigned id=0,country=0;uintptr_t event=0,scope=0;unsigned count=0;uintptr_t options=0;};
struct EventView {ResearchView own;std::vector<EventRow> rows;};
struct EventPlan {DWORD event=0,option=0,command=0;};
EventPlan g_events;
#include "event_new_witness.h"
bool EventsNewBindings() {
    if(!AgentVersionNew(g_sha.c_str()) || !ResearchBindings() ||
       !ResearchType(g_events.event,".?AVCEvent@@") || g_events.event!=A1194(0x2a16008) ||
       !ResearchType(g_events.option,".?AVCEventOption@@") || g_events.option!=A1194(0x2a15f68))return false;
    if (ProfileActiveFor(g_sha.c_str()) && !g_profile.eventWitnesses.empty()) {
        for (const auto& witness : g_profile.eventWitnesses) {
            const BYTE* disk = FileAt(witness.rva, witness.len);
            if (!disk || memcmp(disk, witness.bytes, witness.len) ||
                !TimeCode(witness.rva, witness.len)) return false;
        }
        return true;
    }
    const EventNewWitness* list = AgentVersion1202(g_sha.c_str()) ? g_eventNewWitnesses1202 : (AgentVersion1201(g_sha.c_str()) ? g_eventNewWitnesses1201 : g_eventNewWitnesses);
    const size_t n = sizeof(g_eventNewWitnesses) / sizeof(g_eventNewWitnesses[0]);
    for(size_t i=0;i<n;++i) {
        const auto& witness = list[i];
        const BYTE* disk=FileAt(witness.rva,sizeof(witness.bytes));
        if(!disk || memcmp(disk,witness.bytes,sizeof(witness.bytes)) ||
           !TimeCode(witness.rva,sizeof(witness.bytes)))return false;
    }
    return true;
}
bool EventsBindings() {
    if(AgentVersionNew(g_sha.c_str()))return EventsNewBindings();
    if(g_sha!="7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5")return false;
    if(!ResearchBindings() || !ResearchType(g_events.event,".?AVCEvent@@") ||
       !ResearchType(g_events.option,".?AVCEventOption@@") ||
       !ResearchType(g_events.command,".?AVCSelectEventOptionCommand@@") ||
       ResearchFileSlot(g_events.command,9)!=0x153afb0 || ResearchFileSlot(g_events.command,10)!=0x153a110)return false;
    const DWORD fns[]={0x1539e40,0x153afb0,0x153a110,0x1180110,0x117fe30,0x1539c20,0x1539ba0,0x1239aa0,0x1e9ad0};
    for(DWORD fn:fns) {DWORD n=NativeFunctionBytes(fn,16384);if(!n || !TimeCode(fn,n))return false;}
    return TimeCode(0x1539cb0,35) && TimeCode(0x21c9af0,16) && TimeCode(0x21c9b00,16) && TimeCode(0x1dae40,48) && TimeCode(0x123b740,57);
}
bool EventsCurrent(EventView& v) {
    uintptr_t data=0;unsigned count=0,capacity=0;
    if(!EventsBindings() || !ResearchCurrent(v.own) ||
       !Ptr((void*)(v.own.state+0x560),data) || !Read((void*)(v.own.state+0x568),&capacity,4) ||
       !Read((void*)(v.own.state+0x56c),&count,4) || count>1024 || capacity<count || (count&&!data))return false;
    std::set<unsigned> ids;
    for(unsigned i=0;i<count;++i) {
        EventRow row;uintptr_t at=data+(size_t)i*0x38;
        if(!Read((void*)at,&row.id,4) || !row.id || row.id>INT_MAX || !ids.insert(row.id).second ||
           !Ptr((void*)(at+8),row.event) || !ResearchObject(row.event,g_events.event) ||
           !Ptr((void*)(at+0x10),row.scope) || !row.scope ||
           !Read((void*)(row.scope+8),&row.country,4))return false;
        // Match the original restore-local-event path's direct country case.
        // State/character-only contexts are unavailable, not silently empty.
        if(!row.country || row.country>INT_MAX)return false;
        if(row.country!=v.own.country)continue;
        if(!Ptr((void*)(row.event+0x368),row.options) || !Read((void*)(row.event+0x374),&row.count,4) ||
           !row.count || row.count>128 || !row.options)return false;
        BYTE scope[0xb0];if(!Read((void*)row.scope,scope,sizeof(scope)))return false;
        v.rows.push_back(row);
    }
    return true;
}
// Window +0x70 is the originating tag; copied scope +0x78/+8 identifies the recipient.
struct EventWindowRow {unsigned id=0,country=0,scope_country=0;uintptr_t object=0,event=0;unsigned char active=0;};
bool EventWindowRead(std::vector<EventWindowRow>& rows) {
    bool updated=AgentVersionNew(g_sha.c_str());
    if(!EventsBindings() || (!updated && (!TimeCode(0x12381a0) || !TimeCode(0x1239aa0) || !TimeCode(0x123c410) ||
       !TimeCode(0xb43150) || !TimeCode(0x1205a0))))return false;
    uintptr_t app=0,gui=0,items=0;unsigned count=0,capacity=0;
    if(!Ptr(g_base+NativeAdapter_Symbol(NSY_APP),app) || !app || !Ptr((void*)(app+0x4f8),gui) ||
       !ResearchObject(gui,updated?A1194(0x29c7580):0x294a688) || !Ptr((void*)(gui+(updated?0xd48:0xc68)),items) ||
       !Read((void*)(gui+(updated?0xd50:0xc70)),&capacity,4) || !Read((void*)(gui+(updated?0xd54:0xc74)),&count,4) ||
       count>4096 || capacity<count || (count&&!items))return false;
    std::set<uintptr_t> seen;
    for(unsigned i=0;i<count;++i) {
        uintptr_t observer=0,table=0;if(!Ptr((void*)(items+i*8),observer))return false;
        if(!observer){if(updated)continue;return false;}if(!Ptr((void*)observer,table))return false;
        if(table!=(uintptr_t)(g_base+(updated?A1194(0x2a20858):0x29a4840)))continue;
        if(observer<0x28)return false;EventWindowRow row;row.object=observer-0x28;uintptr_t owner=0;
        if(!seen.insert(row.object).second || !ResearchObject(row.object,updated?A1194(0x2a20830):0x29a4818) ||
           !Ptr((void*)(row.object+0x58),owner) || owner!=app ||
           !Read((void*)(row.object+0x60),&row.id,4) || (!updated && (!Read((void*)(row.object+0x70),&row.country,4) || !row.country || row.country>INT_MAX)) ||
           !Read((void*)(row.object+0x80),&row.scope_country,4) || !row.scope_country || row.scope_country>INT_MAX ||
           !Ptr((void*)(row.object+0x68),row.event) || !ResearchObject(row.event,g_events.event) ||
           !Read((void*)(row.object+0x338),&row.active,1) || row.active>1)return false;
        rows.push_back(row);
    }return true;
}
bool EventOption(const EventRow& row,unsigned index,uintptr_t& option,bool& allowed) {
    unsigned nativeIndex=~0u;
    if(index>=row.count || !Ptr((void*)(row.options+index*8),option) || !ResearchObject(option,g_events.option) ||
       !Read((void*)(option+0x1f0),&nativeIndex,4) || nativeIndex!=index)return false;
    unsigned char result=((unsigned char (__fastcall*)(void*,void*,unsigned char))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x15d4f80):0x1539cb0)))((void*)option,(void*)row.scope,1);
    if(result>1)return false;allowed=result!=0;
    return true;
}
bool EventText(DWORD getter,uintptr_t item,uintptr_t scope,std::string& out) {
    NativeString text={};
    ((void* (__fastcall*)(void*,NativeString*,void*))(g_base+getter))((void*)item,&text,(void*)scope);
    return NativeTextConsume(text,out);
}
#include "event_effect_tree.inc"
struct PopupItem {
    uintptr_t ptr = 0;
    uint32_t id = 0;
    unsigned char sourceType = 0;
    bool canAccept = false;
    unsigned senderCountry = 0;
    std::string senderTag;
    std::string kind;
    std::string title;
    std::string description;
};
static uintptr_t g_dismissedPopupPtr = 0;
static unsigned g_dismissedPopupId = 0;
static unsigned char g_dismissedPopupType = 0;

static uint32_t PopupIdFromPtr(uintptr_t ptr, const std::vector<PopupItem>& existing) {
    uint64_t h = (uint64_t)ptr ^ ((uint64_t)ptr >> 30);
    h *= 0xbf58476d1ce4e5b9ull;
    h ^= h >> 27;
    uint32_t id = (uint32_t)(h & 0x7fffffffu);
    if(!id)id = 1u;
    for(;;) {
        bool clash = false;
        for(const auto& x : existing) {
            if(x.id == id && x.ptr != ptr) {clash = true; break;}
        }
        if(!clash)break;
        id = (id == 0x7fffffffu) ? 1u : (id + 1u);
    }
    return id;
}

static void UiTruncateUtf8Safe(std::string& s, size_t maxBytes) {
    if(s.size() <= maxBytes)return;
    size_t cut = maxBytes;
    while(cut > 0 && ((unsigned char)s[cut] & 0xc0u) == 0x80u)--cut;
    s.resize(cut);
}

static void UiReadPopupBodyText(uintptr_t win, std::string& out) {
    out.clear();
    if(!win)return;
    static const char* const kBodyNames[] = {
        "description", "message", "focus_name", "tech_name", "equipment_name"
    };
    for(const char* name : kBodyNames) {
        if(UiReadWindowChildText(win, name, out) && !out.empty())return;
    }
}

bool PopupsRead(bool& available, std::vector<PopupItem>& out) {
    out.clear();
    available = UiPopupWitnessesReady();
    if(!available)return true;
    unsigned country = 0;
    if(ReadPlayerCountry(country) != APC_READY || !country) {available = false; return true;}
    uintptr_t app = 0, gui = 0;
    if(!Ptr(g_base + NativeAdapter_Symbol(NSY_APP), app) || !UiObjectMatchesVtable(app, kRvaInGameIdlerVt) ||
       !Ptr((void*)(app + 0x4f8), gui) || !UiObjectMatchesVtable(gui, kRvaGameGuiVt)) {
        available = false;
        return true;
    }
    uintptr_t items = 0;
    unsigned count = 0, cap = 0;
    if(Ptr((void*)(gui + 0xd48), items) && Read((void*)(gui + 0xd50), &cap, 4) && Read((void*)(gui + 0xd54), &count, 4) &&
       count <= 4096 && cap >= count && (!count || items)) {
        for(unsigned i = 0; i < count; ++i) {
            uintptr_t p = 0;
            if(!Ptr((void*)(items + (size_t)i * 8), p) || !p)continue;
            uintptr_t subVt = 0;
            if(Ptr((void*)(p + 0x28), subVt) && subVt == (uintptr_t)(g_base + kRvaEventWindowSubVt))continue;
            uintptr_t vt = 0, visSlot = 0, hideSlot = 0;
            if(!Ptr((void*)p, vt) || !Ptr((void*)(vt + 7 * 8), visSlot) || visSlot != (uintptr_t)(g_base + kRvaPopUpIsVisible) || !Ptr((void*)(vt + 8 * 8), hideSlot) || hideSlot != (uintptr_t)(g_base + kRvaPopUpHide))continue;
            unsigned char done = 0;
            if(!Read((void*)(p + 0x5f8), &done, 1) || done != 0)continue;
            uintptr_t win = 0;
            Ptr((void*)(p + 0x5f0), win);
            if(!win)continue;
            if(((unsigned char (__fastcall*)(void*))(g_base + kRvaPopUpIsVisible))((void*)p) == 0)continue;
            std::string kind;
            if(!UiReadRttiClassName(vt, kind) || kind == "CStrategicAirView")continue;
            PopupItem item;
            item.ptr = p;
            item.id = PopupIdFromPtr(p, out);
            item.sourceType = 0;
            item.kind = std::move(kind);
            if(UiVtableIsDiploPopup(vt)) {
                item.canAccept = (vt != (uintptr_t)(g_base + kRvaForeignMpDiploPopupVt));
                uint64_t msgHandle = 0;
                if(Read((void*)(p + 0x1160), &msgHandle, 8) && msgHandle) {
                    uintptr_t msgPtr = ((uintptr_t (__fastcall*)(void*))(g_base + kRvaResolveMsgHandle))((void*)(p + 0x1160));
                    if(msgPtr) {
                        uintptr_t actionPtr = ((uintptr_t (__fastcall*)(void*))(g_base + kRvaGetDiploAction))((void*)msgPtr);
                        uintptr_t actionVt = 0;
                        std::string actionKind;
                        unsigned fromId = 0;
                        if(actionPtr && Ptr((void*)actionPtr, actionVt) && UiReadRttiClassName(actionVt, actionKind) && !actionKind.empty()) {
                            item.kind = std::move(actionKind);
                        }
                        if(actionPtr && Read((void*)(actionPtr + 0x14), &fromId, 4) && fromId && fromId <= 32767) {
                            item.senderCountry = fromId;
                            ResearchView rv;
                            if(ResearchCurrent(rv))TradeTag(rv, fromId, item.senderTag);
                        }
                    }
                }
            }
            UiReadWindowChildText(win, "title", item.title);
            if(item.title.empty() && (item.kind.find("DefaultInfoPopUpWindow") != std::string::npos ||
               item.kind.find("DefaultConfirmationPopUpWindow") != std::string::npos)) {
                UiReadStdStringCopy(p + 0xba8, item.title);
            }
            UiReadPopupBodyText(win, item.description);
            if(item.description.empty() && (item.kind.find("DefaultInfoPopUpWindow") != std::string::npos ||
               item.kind.find("DefaultConfirmationPopUpWindow") != std::string::npos)) {
                UiReadStdStringCopy(p + 0xbc8, item.description);
            }
            UiTruncateUtf8Safe(item.title, 256);
            UiTruncateUtf8Safe(item.description, 256);
            out.push_back(std::move(item));
        }
    }
    uintptr_t handlers = 0;
    unsigned hCount = 0, hCap = 0;
    if(Ptr((void*)(gui + 0xd60), handlers) && Read((void*)(gui + 0xd68), &hCap, 4) && Read((void*)(gui + 0xd6c), &hCount, 4) &&
       hCount <= 256 && hCap >= hCount && (!hCount || handlers)) {
        for(unsigned hi = 0; hi < hCount; ++hi) {
            uintptr_t h = 0;
            if(!Ptr((void*)(handlers + (size_t)hi * 8), h) || !UiObjectMatchesVtable(h, kRvaNotifHandlerVt))continue;
            uintptr_t hwin = 0;
            unsigned char hflags = 0;
            if(!Ptr((void*)(h + 0x38), hwin) || !hwin || !Read((void*)(hwin + 0xa5), &hflags, 1) || (hflags & 8u) == 0)continue;
            uintptr_t box = 0;
            if(!Ptr((void*)(h + 0x40), box) || !UiObjectMatchesVtable(box, kRvaOverlapBoxVt))continue;
            uintptr_t node = 0;
            Ptr((void*)(box + 0xb8), node);
            for(unsigned guard = 0; node && guard < 256; ++guard) {
                uintptr_t elem = 0, next = 0;
                Ptr((void*)node, elem);
                Ptr((void*)(node + 0x10), next);
                node = next;
                if(!UiObjectMatchesVtable(elem, kRvaNotifContainerVt))continue;
                uintptr_t notif = 0;
                if(!Ptr((void*)(elem + 0x48), notif) || !notif)continue;
                uintptr_t nvt = 0;
                if(!Ptr((void*)notif, nvt))continue;
                std::string kind;
                if(!UiReadRttiClassName(nvt, kind))continue;
                unsigned char closed = 0;
                if(!Read((void*)(notif + 0x618), &closed, 1) || closed != 0)continue;
                uintptr_t nwin = 0;
                Ptr((void*)(notif + 0x50), nwin);
                PopupItem item;
                item.ptr = notif;
                item.id = PopupIdFromPtr(notif, out);
                item.sourceType = 1;
                item.kind = std::move(kind);
                if(nwin)UiReadWindowChildText(nwin, "title", item.title);
                if(item.title.empty() && item.kind == "CLegacyMessagePopUpNotification") {
                    UiReadStdStringCopy(notif + 0x620, item.title);
                }
                if(nwin)UiReadPopupBodyText(nwin, item.description);
                if(item.description.empty() && item.kind == "CLegacyMessagePopUpNotification") {
                    UiReadStdStringCopy(notif + 0x640, item.description);
                }
                if(item.title.empty())item.title = item.kind;
                UiTruncateUtf8Safe(item.title, 256);
                UiTruncateUtf8Safe(item.description, 256);
                out.push_back(std::move(item));
            }
        }
    }
    uintptr_t mgr = 0, arr = 0;
    unsigned reqCount = 0, mgrCountry = 0;
    if(Ptr((void*)(app + 0x7b0), mgr) && mgr &&
       Ptr((void*)mgr, arr) && Read((void*)(mgr + 0x18), &reqCount, 4) &&
       Read((void*)(mgr + 0x28), &mgrCountry, 4) && mgrCountry == country &&
       reqCount <= 256 && (!reqCount || arr)) {
        for(unsigned ri = 0; ri < reqCount; ++ri) {
            uintptr_t ic = 0;
            if(!Ptr((void*)(arr + (size_t)ri * 8), ic) || !UiObjectMatchesVtable(ic, kRvaDiploRequestIconVt))continue;
            uint64_t msgHandle = 0;
            unsigned char responded = 1;
            if(!Read((void*)(ic + 0x5f8), &msgHandle, 8) || !msgHandle ||
               !Read((void*)(ic + 0x600), &responded, 1) || responded != 0)continue;
            PopupItem item;
            item.ptr = ic;
            item.id = PopupIdFromPtr(ic, out);
            item.sourceType = 2;
            item.canAccept = true;
            item.kind = "CDiplomacyRequestIcon";
            uintptr_t msgPtr = ((uintptr_t (__fastcall*)(void*))(g_base + kRvaResolveMsgHandle))((void*)(ic + 0x5f8));
            if(msgPtr) {
                uintptr_t actionPtr = ((uintptr_t (__fastcall*)(void*))(g_base + kRvaGetDiploAction))((void*)msgPtr);
                uintptr_t actionVt = 0;
                std::string actionKind;
                unsigned fromId = 0;
                if(actionPtr && Ptr((void*)actionPtr, actionVt) && UiReadRttiClassName(actionVt, actionKind) && !actionKind.empty()) {
                    item.kind = std::move(actionKind);
                }
                if(actionPtr && Read((void*)(actionPtr + 0x14), &fromId, 4) && fromId && fromId <= 32767) {
                    item.senderCountry = fromId;
                    ResearchView rv;
                    if(ResearchCurrent(rv))TradeTag(rv, fromId, item.senderTag);
                }
            }
            uintptr_t icWin = 0;
            if(Ptr((void*)(ic + 0x38), icWin) && icWin) {
                UiReadWindowChildText(icWin, "title", item.title);
                UiReadPopupBodyText(icWin, item.description);
            }
            if(item.title.empty())item.title = item.kind;
            UiTruncateUtf8Safe(item.title, 256);
            UiTruncateUtf8Safe(item.description, 256);
            out.push_back(std::move(item));
        }
    }
    return true;
}

bool EventsDismissPopup(unsigned id) {
    if(!id)return false;
    bool avail = false;
    std::vector<PopupItem> popups;
    if(!PopupsRead(avail, popups) || !avail)return false;
    const PopupItem* target = nullptr;
    for(const auto& item : popups) {
        if(item.id == id) {target = &item; break;}
    }
    if(!target || !target->ptr)return false;
    g_dismissedPopupPtr = target->ptr;
    g_dismissedPopupId = id;
    g_dismissedPopupType = target->sourceType;
    if(target->sourceType == 1) {
        *(volatile unsigned char*)(target->ptr + 0x618) = 1;
        return true;
    }
    if(target->sourceType == 2) {
        if(!UiObjectMatchesVtable(target->ptr, kRvaDiploRequestIconVt))return false;
        ((void (__fastcall*)(void*, int, unsigned char))(g_base + kRvaReqIconRightClick))((void*)target->ptr, 2, 0);
        return true;
    }
    uintptr_t vt = 0;
    if(Ptr((void*)target->ptr, vt) && UiVtableIsDiploPopup(vt)) {
        uintptr_t declineFn = 0;
        if(Ptr((void*)(vt + 14 * 8), declineFn) &&
           (declineFn == (uintptr_t)(g_base + kRvaDiploBaseDecline) ||
            declineFn == (uintptr_t)(g_base + kRvaForeignMpDecline))) {
            ((void (__fastcall*)(void*))declineFn)((void*)target->ptr);
        }
    }
    *(volatile unsigned char*)(target->ptr + 0x5f8) = 1;
    ((void (__fastcall*)(void*))(g_base + kRvaPopUpHide))((void*)target->ptr);
    return true;
}

bool EventsAcceptPopup(unsigned id) {
    if(!id)return false;
    bool avail = false;
    std::vector<PopupItem> popups;
    if(!PopupsRead(avail, popups) || !avail)return false;
    const PopupItem* target = nullptr;
    for(const auto& item : popups) {
        if(item.id == id) {target = &item; break;}
    }
    if(!target || !target->ptr || !target->canAccept)return false;
    g_dismissedPopupPtr = target->ptr;
    g_dismissedPopupId = id;
    g_dismissedPopupType = target->sourceType;
    if(target->sourceType == 2) {
        if(!UiObjectMatchesVtable(target->ptr, kRvaDiploRequestIconVt))return false;
        ((void (__fastcall*)(void*, int, unsigned char))(g_base + kRvaReqIconRightClick))((void*)target->ptr, 1, 0);
        return true;
    }
    if(target->sourceType == 0) {
        uintptr_t vt = 0;
        if(!Ptr((void*)target->ptr, vt) || !UiVtableIsDiploPopup(vt) || vt == (uintptr_t)(g_base + kRvaForeignMpDiploPopupVt))return false;
        ((void (__fastcall*)(void*))(g_base + kRvaDiploBaseAccept))((void*)target->ptr);
        ((void (__fastcall*)(void*))(g_base + kRvaPopUpHide))((void*)target->ptr);
        return true;
    }
    return false;
}

int EventsDismissedPopup(unsigned id) {
    if(!id || id != g_dismissedPopupId || !g_dismissedPopupPtr)return -1;
    bool avail = false;
    std::vector<PopupItem> popups;
    if(!PopupsRead(avail, popups) || !avail)return -1;
    for(const auto& item : popups) {
        if(item.ptr == g_dismissedPopupPtr && item.id == id)return 0;
    }
    return 1;
}

bool EventsSignature(uint64_t& hash);
static bool EventsOnlySignature(uint64_t& hash) {
    EventView v;if(!EventsCurrent(v))return false;hash=1469598103934665603ull;
    for(const EventRow& row:v.rows) {
        hash=(hash^row.id)*1099511628211ull;hash=(hash^row.event)*1099511628211ull;
        for(unsigned i=0;i<row.count;++i) {uintptr_t option=0;bool allowed=false;if(!EventOption(row,i,option,allowed))return false;
            if(allowed)hash=(hash^(uint64_t)option^(uint64_t)i)*1099511628211ull;}
    }return true;
}
int EventsPending() {
    if(!AgentVersionNew(g_sha.c_str())) {if(!EventsBindings())return -1;EventView v;return EventsCurrent(v)?(int)v.rows.size():-2;}
    ResearchView own;DWORD table=0;uintptr_t data=0;unsigned count=0,capacity=0,pending=0;
    if(!ResearchCurrent(own) || !ResearchType(table,".?AVCEvent@@") ||
       !Ptr((void*)(own.state+0x560),data) || !Read((void*)(own.state+0x568),&capacity,4) ||
       !Read((void*)(own.state+0x56c),&count,4) || count>1024 || capacity<count || (count&&!data))return -2;
    std::set<unsigned> ids;
    for(unsigned i=0;i<count;++i) {
        unsigned id=0,country=0,optionsCount=0;uintptr_t event=0,scope=0,options=0,at=data+(size_t)i*0x38;
        if(!Read((void*)at,&id,4) || !id || id>INT_MAX || !ids.insert(id).second ||
           !Ptr((void*)(at+8),event) || !ResearchObject(event,table) ||
           !Ptr((void*)(at+0x10),scope) || !scope || !Read((void*)(scope+8),&country,4) ||
           !country || country>INT_MAX)return -2;
        if(country!=own.country)continue;
        if(!Ptr((void*)(event+0x368),options) || !Read((void*)(event+0x374),&optionsCount,4) ||
           !options || !optionsCount || optionsCount>128)return -2;
        ++pending;
    }
    return (int)pending;
}
int PopupsPending(void) {
    bool avail = false;
    std::vector<PopupItem> popups;
    if(!PopupsRead(avail, popups))return -1;
    if(!avail)return 0;
    return (int)popups.size();
}
bool EventsJson(const char* path) {
    EventView v;if(!EventsCurrent(v))return false;
    bool popupsAvail=false;std::vector<PopupItem> popups;PopupsRead(popupsAvail,popups);
    FILE* file=nullptr;if(fopen_s(&file,path,"wb")||!file)return false;
    fprintf(file,"{\"available\":true,\"complete\":true,\"country_id\":%u,\"pending_count\":%zu,"
        "\"popups_available\":%s,\"dismiss_popup_available\":%s,\"accept_popup_available\":%s,\"popups\":[",
        v.own.country,v.rows.size(),popupsAvail?"true":"false",popupsAvail?"true":"false",popupsAvail?"true":"false");
    for(size_t pi=0;pi<popups.size();++pi) {
        const auto& p=popups[pi];
        if(pi)fputc(',',file);
        const char* sourceName=p.sourceType==2?"\"diplomacy_request\"":p.sourceType==1?"\"notification\"":"\"popup_window\"";
        fprintf(file,"{\"index\":%zu,\"id\":%u,\"source\":%s,\"can_accept\":%s",pi,p.id,sourceName,p.canAccept?"true":"false");
        if(p.senderCountry) {
            fprintf(file,",\"sender_country_id\":%u",p.senderCountry);
            if(!p.senderTag.empty()){fputs(",\"sender_tag\":",file);UiJsonString(file,p.senderTag);}
        }
        fputs(",\"kind\":",file);UiJsonString(file,p.kind);
        fputs(",\"title\":",file);UiJsonString(file,p.title);
        fputs(",\"description\":",file);UiJsonString(file,p.description);
        fputc('}',file);
    }
    fprintf(file,"],\"scope\":\"pending_native_direct_country_choices\",\"events\":[");
    bool ok=true;unsigned emitted=0;
    bool fullTree=EventEffectTreeReady();
    for(const EventRow& row:v.rows) {
        std::string title,description,evKey;
        bool updated=AgentVersionNew(g_sha.c_str());
        if(!EventText(updated?A1194(0x120cce0):0x1180110,row.event,row.scope,title)||!EventText(updated?A1194(0x120ca00):0x117fe30,row.event,row.scope,description)){ok=false;break;}
        EventReadKeyString(row.event,evKey);
        bool isNews=EventReadFlagByte(row.event,0x424u);
        std::set<uintptr_t> visited;
        visited.insert(row.event);
        fprintf(file,"%s{\"id\":%u,\"requires_choice\":true,\"is_news\":%s,\"event_key\":",emitted?",":"",row.id,isNews?"true":"false");
        ResearchJsonString(file,evKey);
        fprintf(file,",\"title\":");ResearchJsonString(file,title);
        fprintf(file,",\"description\":");ResearchJsonString(file,description);
        if(fullTree) {
            EffectInspection imm=EventInspectEffectRoot(row.event+0x238u,row.scope,true);
            if(!imm.visibleText.empty()){fprintf(file,",\"immediate_effects_text\":");ResearchJsonString(file,imm.visibleText);}
            if(!imm.hiddenText.empty()){fprintf(file,",\"immediate_hidden_effects_text\":");ResearchJsonString(file,imm.hiddenText);}
            if(!imm.triggered.empty()){fprintf(file,",\"immediate_triggered_events\":");EventEmitTriggeredListJson(file,imm.triggered,row.scope,visited,1);}
            EffectInspection aft=EventInspectEffectRoot(row.event+0x310u,row.scope,true);
            if(!aft.visibleText.empty()){fprintf(file,",\"after_effects_text\":");ResearchJsonString(file,aft.visibleText);}
            if(!aft.hiddenText.empty()){fprintf(file,",\"after_hidden_effects_text\":");ResearchJsonString(file,aft.hiddenText);}
            if(!aft.triggered.empty()){fprintf(file,",\"after_triggered_events\":");EventEmitTriggeredListJson(file,aft.triggered,row.scope,visited,1);}
        }
        fprintf(file,",\"option_scope\":\"original_ui_visible_only\",\"options\":[");unsigned visible=0;
        for(unsigned i=0;i<row.count;++i) {uintptr_t option=0;bool allowed=false;std::string text,effects;
            if(!EventOption(row,i,option,allowed)){ok=false;break;}
            if(!allowed)continue;
            if(!EventText(updated?A1194(0x15d4ef0):0x1539c20,option,row.scope,text)||!EventText(updated?A1194(0x15d4e70):0x1539ba0,option,row.scope,effects)){ok=false;break;}
            fprintf(file,"%s{\"index\":%u,\"can_select\":true,\"text\":",visible?",":"",i);++visible;
            ResearchJsonString(file,text);fprintf(file,",\"effects_text\":");ResearchJsonString(file,effects);
            if(fullTree) {
                EffectInspection oTree=EventInspectEffectRoot(option+0x120u,row.scope,false);
                if(!oTree.hiddenText.empty()){fprintf(file,",\"hidden_effects_text\":");ResearchJsonString(file,oTree.hiddenText);}
                if(!oTree.triggered.empty()){fprintf(file,",\"triggered_events\":");EventEmitTriggeredListJson(file,oTree.triggered,row.scope,visited,1);}
                fprintf(file,",\"effects_scope\":\"native_full_effect_tree_with_hidden_and_triggered_events\",\"complete_effects_available\":true}");
            } else {
                fprintf(file,",\"effects_scope\":\"native_ui_tooltip_not_full_scripts\",\"complete_effects_available\":false}");
            }
        }
        fprintf(file,"]}");if(!ok)break;++emitted;
    }
    fprintf(file,"]}");if(fclose(file))ok=false;return ok;
}
int EventsChoose(unsigned id,unsigned index) {
    EventView v;if(!EventsCurrent(v))return 0;
    for(const EventRow& row:v.rows)if(row.id==id) {
        uintptr_t option=0;bool allowed=false;if(!EventOption(row,index,option,allowed)||!allowed)return 0;
        std::vector<EventWindowRow> windows;if(!EventWindowRead(windows))return 0;uintptr_t target=0;
        for(const auto& w:windows)if(w.id==id && w.scope_country==v.own.country && w.event==row.event && w.active) {
            if(target)return 0;target=w.object;
        }
        if(!target)return 0;
        // The approved original handler reads only the option payload at +8.
        // It queues the choice once and clears its own active flag for GUI removal.
        uintptr_t payload[2]={0,option};
        ((void (__fastcall*)(void*,void*))(g_base+(AgentVersionNew(g_sha.c_str())?A1194(0x12c7580):0x1239aa0)))((void*)target,payload);
        unsigned char active=1;return Read((void*)(target+0x338),&active,1)&&!active?1:0;
    }return 0;
}
int EventsChosen(unsigned id) {
    EventView v;if(!EventsCurrent(v))return -1;for(const EventRow& r:v.rows)if(r.id==id)return 0;
    std::vector<EventWindowRow> windows;if(!EventWindowRead(windows))return -1;
    for(const auto& w:windows)if(w.id==id && w.scope_country==v.own.country)return 0;return 1;
}

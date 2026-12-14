#pragma once
#include <string.h>
#include "rva_map_1201.h"
#include "rva_map_1202.h"
#define AGENT_VERSION_OLD "7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5"
#define AGENT_VERSION_1194 "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037"
#define AGENT_VERSION_1201 "b6eac19f0ebf966a2bf2025c0fd1baa187468e4078ad15bcfbb712a26f65e432"
#define AGENT_VERSION_1202 "7c0be4eabf7dff4b9f0196850587325668f383180ae27a6d50623ce307683ecf"
#define AGENT_VERSION_NEW AGENT_VERSION_1194
static int AgentVersionOld(const char* s) {return s && !strcmp(s,AGENT_VERSION_OLD);}
static int AgentVersion1194(const char* s) {return s && !strcmp(s,AGENT_VERSION_1194);}
static int AgentVersion1201(const char* s) {return s && !strcmp(s,AGENT_VERSION_1201);}
static int AgentVersion1202(const char* s) {return s && !strcmp(s,AGENT_VERSION_1202);}
static int AgentVersion120x(const char* s) {
#ifdef AGENT_VERSION_PROFILE_ENABLED
    if (ProfileActiveFor(s) && g_profile.family == "120x") return 1;
#endif
    return AgentVersion1201(s) || AgentVersion1202(s);
}
static int AgentVersionNew(const char* s) {return AgentVersion1194(s) || AgentVersion120x(s);}
static unsigned AgentRva1201(const char* s,unsigned rva1201) {
#ifdef AGENT_VERSION_PROFILE_ENABLED
    if (ProfileActiveFor(s)) return ProfileLookupRva1201(rva1201);
#endif
    return AgentVersion1201(s)?rva1201:AgentVersion1202(s)?AgentMapRva1202(rva1201):0u;
}
static unsigned AgentRva(const char* s,unsigned rva1194) {
    if (AgentVersion1194(s)) return rva1194;
    if (AgentVersion120x(s)) return AgentRva1201(s, AgentMapRva1201(rva1194));
    return 0u;
}
static unsigned AgentEqStatShift(const char* s) {
#ifdef AGENT_VERSION_PROFILE_ENABLED
    if (ProfileActiveFor(s)) return g_profile.eqStatShift;
#endif
    return AgentVersion1202(s)?8u:0u;
}
static unsigned AgentEqStatCount(const char* s) {
#ifdef AGENT_VERSION_PROFILE_ENABLED
    if (ProfileActiveFor(s)) return g_profile.eqStatCount;
#endif
    return AgentVersion1202(s)?79u:78u;
}
static unsigned AgentCombatCtxCall1(const char* s) {
#ifdef AGENT_VERSION_PROFILE_ENABLED
    if (ProfileActiveFor(s)) return g_profile.combatCtxCall1;
#endif
    return AgentVersion1202(s)?0xbf8u:0xbd1u;
}
static unsigned AgentCombatCtxCall2(const char* s) {
#ifdef AGENT_VERSION_PROFILE_ENABLED
    if (ProfileActiveFor(s)) return g_profile.combatCtxCall2;
#endif
    return AgentVersion1202(s)?0xc11u:0xbeau;
}
#ifndef A1194
#define A1194(rva) AgentRva(g_sha.c_str(),(unsigned)(rva))
#endif
#ifndef A1201
#define A1201(rva) AgentRva1201(g_sha.c_str(),(unsigned)(rva))
#endif
#ifndef EQ_OFF
#define EQ_OFF(off) ((unsigned)(off)+AgentEqStatShift(g_sha.c_str()))
#endif
static int AgentVersionSupported(const char* s) {return AgentVersionOld(s) || AgentVersionNew(s);}
static unsigned AgentRva3(const char* s,unsigned r1193,unsigned r1194) {return AgentVersionOld(s)?r1193:AgentRva(s,r1194);}
#ifndef A3
#define A3(r1193,r1194) AgentRva3(g_sha.c_str(),(unsigned)(r1193),(unsigned)(r1194))
#endif
static unsigned AgentPauseSlot(const char* s) {
#ifdef AGENT_VERSION_PROFILE_ENABLED
    if (ProfileActiveFor(s)) return g_profile.pauseSlot;
#endif
    return AgentVersionOld(s)?93u:AgentVersionNew(s)?94u:0u;
}
static unsigned AgentToggleSlot(const char* s) {
#ifdef AGENT_VERSION_PROFILE_ENABLED
    if (ProfileActiveFor(s)) return g_profile.toggleSlot;
#endif
    return AgentVersionOld(s)?71u:AgentVersionNew(s)?72u:0u;
}
static unsigned AgentHourTick(const char* s) {
#ifdef AGENT_VERSION_PROFILE_ENABLED
    if (ProfileActiveFor(s)) return g_profile.hourTick;
#endif
    return AgentVersionOld(s)?0x1cf000u:AgentVersion1194(s)?0x1e5660u:AgentVersion1201(s)?0x1e57e0u:AgentVersion1202(s)?0x1e5a00u:0u;
}
static unsigned AgentHourGate(const char* s) {
#ifdef AGENT_VERSION_PROFILE_ENABLED
    if (ProfileActiveFor(s)) return g_profile.hourGate;
#endif
    return AgentVersionOld(s)?0x1cf497u:AgentVersion1194(s)?0x1e5af7u:AgentVersion1201(s)?0x1e5c77u:AgentVersion1202(s)?0x1e5e97u:0u;
}
static unsigned AgentHourAlarm(const char* s) {
#ifdef AGENT_VERSION_PROFILE_ENABLED
    if (ProfileActiveFor(s)) return g_profile.hourAlarm;
#endif
    return AgentVersionOld(s)?0x1ee6b0u:AgentVersion1194(s)?0x204770u:AgentVersion1201(s)?0x204910u:AgentVersion1202(s)?0x204b70u:0u;
}
static unsigned AgentLoadTarget(const char* s) {
#ifdef AGENT_VERSION_PROFILE_ENABLED
    if (ProfileActiveFor(s)) return g_profile.loadTarget;
#endif
    return AgentVersion1194(s)?0xe0bb70u:AgentVersion1201(s)?0xe0f240u:AgentVersion1202(s)?0xe10fd0u:0u;
}

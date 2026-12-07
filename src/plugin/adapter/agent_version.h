#pragma once
#include <string.h>
#include "rva_map_1201.h"
#define AGENT_VERSION_OLD "7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5"
#define AGENT_VERSION_1194 "bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037"
#define AGENT_VERSION_1201 "b6eac19f0ebf966a2bf2025c0fd1baa187468e4078ad15bcfbb712a26f65e432"
#define AGENT_VERSION_NEW AGENT_VERSION_1194
static int AgentVersionOld(const char* s) {return s && !strcmp(s,AGENT_VERSION_OLD);}
static int AgentVersion1194(const char* s) {return s && !strcmp(s,AGENT_VERSION_1194);}
static int AgentVersion1201(const char* s) {return s && !strcmp(s,AGENT_VERSION_1201);}
static int AgentVersionNew(const char* s) {return AgentVersion1194(s) || AgentVersion1201(s);}
static unsigned AgentRva(const char* s,unsigned rva1194) {return AgentVersion1194(s)?rva1194:AgentVersion1201(s)?AgentMapRva1201(rva1194):0u;}
#ifndef A1194
#define A1194(rva) AgentRva(g_sha.c_str(),(unsigned)(rva))
#endif
static int AgentVersionSupported(const char* s) {return AgentVersionOld(s) || AgentVersionNew(s);}
static unsigned AgentRva3(const char* s,unsigned r1193,unsigned r1194) {return AgentVersionOld(s)?r1193:AgentRva(s,r1194);}
#ifndef A3
#define A3(r1193,r1194) AgentRva3(g_sha.c_str(),(unsigned)(r1193),(unsigned)(r1194))
#endif
static unsigned AgentPauseSlot(const char* s) {return AgentVersionOld(s)?93u:AgentVersionNew(s)?94u:0u;}
static unsigned AgentToggleSlot(const char* s) {return AgentVersionOld(s)?71u:AgentVersionNew(s)?72u:0u;}
static unsigned AgentHourTick(const char* s) {return AgentVersionOld(s)?0x1cf000u:AgentVersion1194(s)?0x1e5660u:AgentVersion1201(s)?0x1e57e0u:0u;}
static unsigned AgentHourGate(const char* s) {return AgentVersionOld(s)?0x1cf497u:AgentVersion1194(s)?0x1e5af7u:AgentVersion1201(s)?0x1e5c77u:0u;}
static unsigned AgentHourAlarm(const char* s) {return AgentVersionOld(s)?0x1ee6b0u:AgentVersion1194(s)?0x204770u:AgentVersion1201(s)?0x204910u:0u;}
static unsigned AgentLoadTarget(const char* s) {return AgentVersion1194(s)?0xe0bb70u:AgentVersion1201(s)?0xe0f240u:0u;}

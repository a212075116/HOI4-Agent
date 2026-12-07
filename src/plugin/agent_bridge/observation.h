#pragma once
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>

#define AO_MAGIC 0x314F4148u
#define AO_VERSION 3u
#define AO_DATE 1u
#define AO_SINGLEPLAYER 2u
#define AO_MODE_KNOWN 4u
#define AO_COUNTRY 8u
#define AO_WORLD 16u
#define AO_TIME 32u
#define AO_ACTIONS 64u
#define AO_TIME_READY 128u
#define AO_RESEARCH 256u
#define AO_CONSTRUCTION 512u
#define AO_PRODUCTION 1024u
#define AO_CAMPAIGN_CATALOG 1048576u
#define AO_POLITICS 524288u
#define AO_EVENTS 2097152u
#define AO_ADVISORS 4194304u
#define AO_TRADE 8388608u
#define AO_TRADE_MANAGE 16777216u
#define AO_UNIT_LOGISTICS 536870912u
#define AO_DIPLOMACY 1073741824u
#define AO_DIPLOMACY_STOP 2147483648u
#define AO_EXERCISE 268435456u
#define AO_FULL_UNIT_IDS 134217728u
#define AO_DEPLOYMENT 67108864u
#define AO_TRAINING 33554432u
#define AO_MILITARY_CANCEL 262144u
#define AO_ORDINARY_MOVE 131072u
#define AO_CAMPAIGN_LOAD 65536u
#define AO_CAMPAIGN_SAVE 32768u
#define AO_INVENTORY 16384
#define AO_MOVEMENT 8192
#define AO_MILITARY 4096
#define AO_FOCUS 2048u
#define AO_OK 0u
#define AO_UNSUPPORTED 1u
#define AO_MODE_UNAVAILABLE 2u
#define AO_MULTIPLAYER 3u
#define AO_WORLD_UNAVAILABLE 4u
#define AO_NATIVE_FAULT 5u
#define AO_DATE_UNAVAILABLE 6u
#define AO_INCONSISTENT 7u
#define AO_LOADING 8u
#define AO_LOAD_FAILED 9u
#define AO_WORLD_EXITED 10u

typedef struct {
    uint32_t magic, version, bytes, pid;
    uint64_t instance, revision, published_ms;
    uint32_t thread, flags, reason, groups;
    int32_t raw, year, month, day, hour;
    uint32_t country, country_reason, reserved;
    uint64_t world_epoch;
    uint32_t paused, time_reason;
    uint64_t action_revision;
} AoSnapshot;

typedef struct {
    volatile LONG sequence;
    uint32_t reserved;
    AoSnapshot snapshot;
} AoMapping;

typedef char AoSnapshotSize[(sizeof(AoSnapshot) == 112) ? 1 : -1];
typedef char AoMappingSize[(sizeof(AoMapping) == 120) ? 1 : -1];
static int AgentObservation_GameHour(int hour) { return hour >= 0 && hour < 24 ? hour + 1 : 0; }
int AgentObservation_InstallLoadBoundary(void);
void AgentObservation_OnGameFrame(DWORD expectedThread,void* object);
void AgentObservation_OnGameThread(DWORD expectedThread);

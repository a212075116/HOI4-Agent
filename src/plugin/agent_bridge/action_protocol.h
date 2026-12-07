#pragma once
#include <stdint.h>
#include "campaign_slots.h"
#define AA_MAGIC 0x31414348u
#define AA_VERSION 1u
#define AA_UNIT_VERSION 2u
#define AA_LEGACY_REQUEST_BYTES 64u
#define AA_UNIT_REQUEST_BYTES 72u
#define AA_PAUSE 1u
#define AA_ADVANCE 2u
#define AA_RESEARCH_QUERY 3u
#define AA_RESEARCH_START 4u
#define AA_RESEARCH_REPLACE 73u
#define AA_CONSTRUCTION_QUERY 5u
#define AA_CONSTRUCTION_QUEUE 6u
#define AA_PRODUCTION_QUERY 7u
#define AA_PRODUCTION_ASSIGN 8u
#define AA_PRODUCTION_CREATE 9u
#define AA_INVENTORY_QUERY 14u
#define AA_CAMPAIGN_SAVE 15u
#define AA_CAMPAIGN_LOAD 16u
#define AA_MILITARY_MOVE 17u
#define AA_MILITARY_ATTACK 18u
#define AA_MILITARY_CANCEL 19u
#define AA_MILITARY_REDEPLOY 13u
#define AA_MILITARY_QUERY 12
#define AA_FOCUS_QUERY 10u
#define AA_FOCUS_SELECT 11u
#define AA_POLITICS_QUERY 20u
#define AA_POLITICS_SELECT 21u
#define AA_CAMPAIGN_QUERY 22u
#define AA_EVENTS_QUERY 23u
#define AA_EVENTS_CHOOSE 24u
#define AA_ADVISORS_APPOINT 25u
#define AA_TRADE_IMPORT 26u
#define AA_TRADE_MODIFY 27u
#define AA_TRADE_CANCEL 28u
#define AA_ARMY_CREATE 31u
#define AA_EXERCISE_START 32u
#define AA_DIPLOMACY_IMPROVE 33u
#define AA_DIPLOMACY_STOP 34u
#define AA_MILITARY_ACCESS 35u
#define AA_AIR_TRAINING 36u
#define AA_AIR_ASSIGN 37u
#define AA_AIR_ENABLE 38u
#define AA_AIR_DISABLE 39u
#define AA_AIR_OPTIONS 40u
#define AA_NAVY_ADD_REGION 41u
#define AA_NAVY_SET_TYPE 42u
#define AA_NAVY_OPTIONS 43u
#define AA_NAVY_RETURN_HOME 44u
#define AA_DECISION_DESCRIBE 45u
#define AA_DECISION_SELECT 46u
#define AA_OFFENSIVE_DELETE 61u
#define AA_OFFENSIVE_OPTIONS 59u
#define AA_OFFENSIVE_CREATE 60u
#define AA_PLAN_ENABLE 57u
#define AA_PLAN_DISABLE 58u
#define AA_FRONTLINE_OPTIONS 54u
#define AA_FRONTLINE_CREATE 55u
#define AA_FRONTLINE_DELETE 56u
#define AA_ARMY_LEADER_OPTIONS 52u
#define AA_ARMY_LEADER_ASSIGN 53u
#define AA_ARMY_TRAINING 51u
#define AA_SUPPLY_MOTOR_SET 68u
#define AA_TEMPLATE_SUPPORT_DIAG 69u
#define AA_PEACE_SELECT 70u
#define AA_PEACE_SUBMIT 71u
#define AA_PEACE_DONE 72u
#define AA_ORDER_OPTIONS 67u
#define AA_OFFENSIVE_SELECTED 66u
#define AA_DECLARE_OPTIONS 64u
#define AA_DECLARE_WAR 65u
#define AA_PLAN_ASSIGN 63u
#define AA_ARMY_ASSIGN 50u
#define AA_WAIT 49u
#define AA_WAR_CANCEL 62u
#define AA_RESEARCH_CLOSE_SCREEN 74u
#define AA_EVENTS_DISMISS_POPUP 75u
#define AA_POLITICS_SELECT_IDEA 76u
#define AA_POLITICS_REPLACE_IDEA 77u
#define AA_DOCTRINE_UNLOCK_GRAND 78u
#define AA_DOCTRINE_UNLOCK_SUB 79u
#define AA_PRODUCTION_SET_MIO 80u
#define AA_TEMPLATE_UPDATE 81u
#define AA_ARMY_CREATE_ALL 82u
#define AA_ARMY_SPLIT_HALF 83u
#define AA_LEADER_PROMOTE 84u
#define AA_ARMY_GROUP_CREATE 85u
#define AA_ARMY_GROUP_ASSIGN 86u
#define AA_ARMY_GROUP_LEADER_ASSIGN 87u
#define AA_RESEARCH_ASSIGN_SCIENTIST 88u
#define AA_LEADER_RECRUIT 89u
#define AA_MAP_QUERY 90u
#define AA_LOCALIZE 91u
#define AA_DIPLOMACY_CALL_ALLY 92u
#define AA_FOCUS_DESCRIBE 93u
#define AA_WORLD_QUERY 94u
#define AA_EVENTS_ACCEPT_POPUP 95u
#define AA_CONSTRUCTION_CANCEL 96u
#define AA_UNIT_DISBAND 97u
#define AA_UNIT_CHANGE_TEMPLATE 98u
#define AA_FALLBACK_CREATE 99u
#define AA_AREA_DEFENSE_CREATE 100u
#define AA_DIPLOMACY_SEND_ATTACHE 101u
#define AA_MARKET_ACCESS 102u
#define AA_REQUEST_LEND_LEASE 103u
#define AA_MARKET_QUERY 104u
#define AA_MARKET_PURCHASE 105u
#define AA_DESIGNER_QUERY 106u
#define AA_DESIGNER_CREATE_VARIANT 107u
#define AA_OCCUPATION_QUERY 108u
#define AA_OCCUPATION_SET_LAW 109u
#define AA_OCCUPATION_SET_TEMPLATE 110u
#define AA_MIO_QUERY 111u
#define AA_MIO_UNLOCK_TRAIT 112u
#define AA_SP_START_PROJECT 113u
#define AA_PEACE_SELECT_PUPPET 114u
#define AA_INTEL_QUERY 115u
#define AA_INTEL_CREATE_AGENCY 116u
#define AA_INTEL_UPGRADE_AGENCY 117u
#define AA_INTEL_RECRUIT_OP 118u
#define AA_INTEL_ASSIGN_MISSION 119u
#define AA_INTEL_START_OP 120u
#define AA_NAVAL_INVASION_CREATE 121u
#define AA_PARADROP_CREATE 122u
#define AA_PEACE_SELECT_ACTION 123u
#define AA_AUTONOMY_CHANGE 124u
#define AA_INTEL_SET_DECRYPTION 125u
#define AA_INTEL_ACTIVATE_DECRYPTION 126u
#define AA_MILITARY_ACTIVATE_ABILITY 127u
#define AA_MILITARY_CANCEL_TRAINING 128u
#define AA_MILITARY_TEMPLATE_DUPLICATE 129u
#define AA_MILITARY_LEADER_LEARN_TRAIT 130u
#define AA_PRODUCTION_SWAP_VARIANT 131u
#define AA_PRODUCTION_SET_CONVERSION 132u
#define AA_MIO_SET_POLICY 133u
#define AA_NAVY_SET_ENGAGEMENT 134u
#define AA_NAVY_SET_REPAIR_MODE 135u
#define AA_PRODUCTION_CREATE_NAVAL 136u
#define AA_PRODUCTION_ASSIGN_DOCKYARDS 137u
#define AA_NAVY_REFIT_SHIP 138u
#define AA_AIR_DEPLOY_WING 139u
#define AA_AIR_REBASE_WING 140u
#define AA_AIR_DISBAND_WING 141u
#define AA_CONSTRUCTION_QUEUE_PROVINCE 142u
#define AA_CONSTRUCTION_BUILD_RAILWAY 143u
#define AA_DIPLOMACY_FACTION_ACTION 144u
#define AA_DIPLOMACY_SEND_VOLUNTEERS 145u
#define AA_DIPLOMACY_RECALL_VOLUNTEERS 146u
#define AA_DIPLOMACY_SEND_LEND_LEASE 147u
#define AA_MARKET_SELL 148u
#define AA_POLITICS_RELEASE_NATION 149u
#define AA_INTEL_BECOME_SPYMASTER 150u
#define AA_PEACE_PASS 151u
#define AA_WAR_OPTIONS 47u
#define AA_WAR_JUSTIFY 48u
#define AA_DEPLOYMENT_START 30u
#define AA_TRAINING_START 29u
#define AA_DONE 2u
#define AA_REJECTED 3u
#define AA_CANCELLED 4u
enum AaCode {AA_OK,AA_BAD_REQUEST,AA_DUPLICATE,AA_SESSION,AA_WORLD,AA_REVISION,AA_EXPIRED,AA_CONTEXT,AA_BUSY,AA_NATIVE,AA_TIMEOUT,AA_OVERSHOOT,AA_EXISTS,AA_NOT_FOUND,AA_EVENT_REQUIRED,AA_ATTENTION_REQUIRED,AA_PEACE_REQUIRED};
typedef struct {
    uint32_t magic,version,bytes,operation;
    uint64_t id,instance,world,revision,deadline;
    uint32_t hours,reserved;
    uint64_t unit;
} AaRequest;
typedef struct {
    uint32_t magic,version,bytes,status;
    uint64_t id,world,revision;
    uint32_t code,paused;
    int32_t before_raw,after_raw;
    uint64_t done_ms;
} AaResponse;
typedef char AaRequestSize[(sizeof(AaRequest)==72)?1:-1];
typedef char AaResponseSize[(sizeof(AaResponse)==64)?1:-1];

static int AaMilitaryOperation(unsigned operation) {
    return operation==AA_NAVY_SET_ENGAGEMENT || operation==AA_NAVY_SET_REPAIR_MODE || operation==AA_NAVY_REFIT_SHIP || operation==AA_AIR_REBASE_WING || operation==AA_AIR_DISBAND_WING || operation==AA_INTEL_ASSIGN_MISSION || operation==AA_UNIT_DISBAND || operation==AA_UNIT_CHANGE_TEMPLATE || operation==AA_ORDER_OPTIONS || operation==AA_PLAN_ASSIGN || operation==AA_ARMY_ASSIGN || operation==AA_NAVY_RETURN_HOME || operation==AA_NAVY_ADD_REGION || operation==AA_NAVY_SET_TYPE || operation==AA_NAVY_OPTIONS || operation==AA_AIR_ASSIGN || operation==AA_AIR_ENABLE || operation==AA_AIR_DISABLE || operation==AA_AIR_OPTIONS || operation==AA_AIR_TRAINING || operation==AA_ARMY_CREATE || operation==AA_EXERCISE_START || operation==AA_MILITARY_REDEPLOY || operation==AA_MILITARY_MOVE || operation==AA_MILITARY_ATTACK || operation==AA_MILITARY_CANCEL;
}
static int AaRequestShapeValid(const AaRequest* request,unsigned bytes) {
    if(request->version==AA_VERSION)return bytes==AA_LEGACY_REQUEST_BYTES && request->bytes==bytes && !request->unit && request->operation!=AA_NAVY_SET_ENGAGEMENT && request->operation!=AA_NAVY_SET_REPAIR_MODE && request->operation!=AA_NAVY_REFIT_SHIP && request->operation!=AA_AIR_REBASE_WING && request->operation!=AA_AIR_DISBAND_WING && request->operation!=AA_INTEL_ASSIGN_MISSION && request->operation!=AA_UNIT_DISBAND && request->operation!=AA_UNIT_CHANGE_TEMPLATE && request->operation!=AA_ORDER_OPTIONS && request->operation!=AA_PLAN_ASSIGN && request->operation!=AA_ARMY_ASSIGN && request->operation!=AA_NAVY_RETURN_HOME && request->operation!=AA_NAVY_ADD_REGION && request->operation!=AA_NAVY_SET_TYPE && request->operation!=AA_NAVY_OPTIONS && request->operation!=AA_AIR_ASSIGN && request->operation!=AA_AIR_ENABLE && request->operation!=AA_AIR_DISABLE && request->operation!=AA_AIR_OPTIONS && request->operation!=AA_AIR_TRAINING && request->operation!=AA_ARMY_CREATE && request->operation!=AA_EXERCISE_START;
    return request->version==AA_UNIT_VERSION && bytes==AA_UNIT_REQUEST_BYTES && request->bytes==bytes &&
        AaMilitaryOperation(request->operation) && request->unit && !request->hours;
}
static uint64_t AaUnit(const AaRequest* request) {
    return request->version==AA_UNIT_VERSION?request->unit:((uint64_t)request->hours<<32)|0x33ull;
}

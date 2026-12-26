#include "../agent_bridge/wait_protocol.h"
#define NATIVE_AGENT_MILITARY_CONTEXT_VERSION 2
#pragma once

#ifdef __cplusplus
extern "C" {
#endif

typedef struct NativeDiplomaticEvent {
    unsigned kind,from,to,result,send;
} NativeDiplomaticEvent;
void* NativeAdapter_HourObserverTarget(void);
int NativeAdapter_WaitPrepare(unsigned flags);
int NativeAdapter_WaitPrepareFiltered(unsigned flags,const unsigned* states,unsigned stateCount,int filterActive);
unsigned NativeAdapter_WaitLostProvince(void);
int NativeAdapter_WaitCheck(unsigned flags,const NativeWaitWatch* watches,unsigned count,unsigned long long* unit);
int NativeAdapter_HourObserverReady(void* detour);
void* NativeAdapter_DiplomaticObserverTarget(void);
void NativeAdapter_DiplomaticObserverReady(int ready);
void NativeAdapter_DiplomacyWorld(unsigned long long world);
int NativeAdapter_ReadDiplomaticEvent(void* action,NativeDiplomaticEvent* out);
void NativeAdapter_RecordDiplomaticEvent(const NativeDiplomaticEvent* event,unsigned long long world,int raw);
int NativeAdapter_MilitaryAccessRequest(unsigned target,unsigned long long world);
int NativeAdapter_MilitaryAccessRequested(unsigned target,unsigned long long world);

enum NativeScriptSymbol {
    NS_EFFECT_MAP, NS_EFFECT_REGISTER, NS_ADD_TOKEN, NS_LEXER_INIT, NS_LEXER_SYNC,
    NS_PARAM_GET, NS_PARAM_CTOR, NS_PARAM_DTOR, NS_PARAM_TAG, NS_TEXT_PACK,
    NS_TEXT_FORMAT, NS_TEXT_APPEND, NS_TRIGGER_MAP, NS_TRIGGER_REGISTER,
    NS_GAME_ALLOC, NS_GAME_FREE, NS_STATIC_TOKENS, NS_SCOPE_MASK, NS_TEMPORARY,
    NS_PARAM_NAME, NS_CONTAINS, NS_CONTAINER, NS_STRING_CTOR, NS_SYMBOL_COUNT
};
#define NG_NONE (-1)
enum NativeGroup {
#define NATIVE_GROUP(id, name, registry, first, second) id,
#define NATIVE_CODE(id, group, key)
#define NATIVE_DATA(id, group, key, bytes)
#define NATIVE_SLOT(id, group, key, type, offset, slot)
#define NATIVE_TABLE(id, group, key, type, offset, slots)
#define NATIVE_FIELD(id, group, key)
#include "symbol_catalog.h"
#undef NATIVE_GROUP
#undef NATIVE_CODE
#undef NATIVE_DATA
#undef NATIVE_SLOT
#undef NATIVE_TABLE
#undef NATIVE_FIELD
    NG_COUNT
};
enum NativeSymbol {
#define NATIVE_GROUP(id, name, registry, first, second)
#define NATIVE_CODE(id, group, key) id,
#define NATIVE_DATA(id, group, key, bytes) id,
#define NATIVE_SLOT(id, group, key, type, offset, slot) id,
#define NATIVE_TABLE(id, group, key, type, offset, slots) id,
#define NATIVE_FIELD(id, group, key)
#include "symbol_catalog.h"
#undef NATIVE_GROUP
#undef NATIVE_CODE
#undef NATIVE_DATA
#undef NATIVE_SLOT
#undef NATIVE_TABLE
#undef NATIVE_FIELD
    NSY_COUNT
};
enum NativeField {
#define NATIVE_GROUP(id, name, registry, first, second)
#define NATIVE_CODE(id, group, key)
#define NATIVE_DATA(id, group, key, bytes)
#define NATIVE_SLOT(id, group, key, type, offset, slot)
#define NATIVE_TABLE(id, group, key, type, offset, slots)
#define NATIVE_FIELD(id, group, key) id,
#include "symbol_catalog.h"
#undef NATIVE_GROUP
#undef NATIVE_CODE
#undef NATIVE_DATA
#undef NATIVE_SLOT
#undef NATIVE_TABLE
#undef NATIVE_FIELD
    NFL_COUNT
};
#define NATIVE_FIELD_MAX 0xFFFFu
enum AgentCountryReason { APC_READY, APC_BINDING_UNAVAILABLE, APC_GETTER_CHANGED, APC_NOT_IN_GAME, APC_WORLD_UNAVAILABLE, APC_UNREADABLE, APC_NO_COUNTRY, APC_INCONSISTENT };
void* NativeAdapter_ObservationFrameTarget(void);
int NativeAdapter_ObserverRestricted(void);
int NativeAdapter_LimitedPlayerReady(void);
void* NativeAdapter_ObservationLoadTarget(void);
void* NativeAdapter_ObservationDestroyTarget(void);
int NativeAdapter_IsCurrentApp(void* object);
int NativeAdapter_RestrictedProductionCreateReady(void);
int NativeAdapter_ProductionCreate(unsigned int equipment);
int NativeAdapter_ProductionCreated(unsigned int equipment);
int NativeAdapter_InventorySignature(unsigned long long* out);
int NativeAdapter_InventoryJson(const char* path);
int NativeAdapter_MovementReady(void);
int NativeAdapter_UnitLogisticsReady(void);
int NativeAdapter_ExerciseReady(void);
int NativeAdapter_FrontlineOptions(const char* path,unsigned army,unsigned long long world,unsigned long long revision);
int NativeAdapter_FrontlineCreate(unsigned army,unsigned choice,unsigned long long world,unsigned long long revision);
int NativeAdapter_FrontlineCreated(void);
int NativeAdapter_FrontlineDelete(unsigned army,unsigned id);
int NativeAdapter_FrontlineDeleted(void);
int NativeAdapter_PlanSet(unsigned army,unsigned id,unsigned enabled);
int NativeAdapter_PlanSelected(void);
int NativeAdapter_TemplateSupportDiagnosticAdd(unsigned,unsigned);
int NativeAdapter_TemplateSupportDiagnosticAdded(unsigned,unsigned);
int NativeAdapter_TemplateUpdate(unsigned packed,unsigned definitionId);
int NativeAdapter_TemplateUpdated(unsigned packed,unsigned definitionId);
int NativeAdapter_SupplyMotorSet(unsigned,unsigned);
int NativeAdapter_SupplyMotorSelected(unsigned,unsigned);
int NativeAdapter_OrdinaryOrderOptions(const char*,unsigned long long);
int NativeAdapter_OffensiveOptions(const char*,unsigned,unsigned long long,unsigned long long);
int NativeAdapter_OffensiveCreateSelected(unsigned army,unsigned choice,unsigned long long world,unsigned long long revision,const unsigned long long* units,unsigned count);
int NativeAdapter_OffensiveCreate(unsigned,unsigned,unsigned long long,unsigned long long);
int NativeAdapter_OffensiveCreated(void);
int NativeAdapter_OffensiveDelete(unsigned,unsigned);
int NativeAdapter_OffensiveDeleted(void);
int NativeAdapter_ArmyLeaderOptions(const char* path,unsigned index,unsigned long long world,unsigned long long revision);
int NativeAdapter_ArmyLeaderAssign(unsigned index,unsigned leader,unsigned long long world,unsigned long long revision);
int NativeAdapter_ArmyLeaderAssigned(void);
int NativeAdapter_ArmyTraining(unsigned index,unsigned enabled);
int NativeAdapter_ArmyTrainingSelected(unsigned enabled);
int NativeAdapter_PlanAssign(unsigned long long unit,unsigned order);
int NativeAdapter_PlanAssigned(unsigned long long unit);
int NativeAdapter_ArmyAssign(unsigned long long unit,unsigned target);
int NativeAdapter_ArmyAssigned(unsigned long long unit);
int NativeAdapter_ArmyCreate(unsigned long long id);
int NativeAdapter_ArmyCreated(unsigned long long id);
int NativeAdapter_ExerciseStart(unsigned long long id,unsigned enabled);
int NativeAdapter_Exercised(unsigned long long id,unsigned enabled);
int NativeAdapter_MilitaryCancelReady(void);
int NativeAdapter_MilitaryCancel(unsigned long long id);
int NativeAdapter_MilitaryCancelled(unsigned long long id);
int NativeAdapter_MilitaryOrdinaryReady(void);
int NativeAdapter_MilitaryOrdinary(unsigned long long id,unsigned target,unsigned attack);
int NativeAdapter_MilitaryRedeploy(unsigned long long id,unsigned target,unsigned long long world,unsigned long long revision);
int NativeAdapter_MilitaryRedeployed(unsigned long long id,unsigned target);
int NativeAdapter_MilitarySignature(unsigned long long* out);
int NativeAdapter_MilitaryJson(const char* path);
int NativeAdapter_AdvisorsSignature(unsigned long long* out);
int NativeAdapter_AdvisorsAppoint(unsigned id);
int NativeAdapter_AdvisorsAppointed(unsigned id);
int NativeAdapter_EventsSignature(unsigned long long* out);
int NativeAdapter_EventsJson(const char* path);
int NativeAdapter_EventsPending(void);
int NativeAdapter_PopupsPending(void);
int NativeAdapter_EventsChoose(unsigned id,unsigned index);
int NativeAdapter_EventsChosen(unsigned id);
int NativeAdapter_EventsDismissPopup(unsigned id);
int NativeAdapter_EventsDismissedPopup(unsigned id);
int NativeAdapter_EventsAcceptPopup(unsigned id);
int NativeAdapter_ConstructionCancel(unsigned queueIndex,unsigned count);
int NativeAdapter_ConstructionCancelled(unsigned queueIndex,unsigned count);
int NativeAdapter_DivisionOptions(const char* path,unsigned long long unit,unsigned long long id,unsigned long long world,unsigned long long revision);
int NativeAdapter_DivisionSubmit(unsigned long long unit,unsigned long long id,unsigned long long world,unsigned long long revision,const char* name,unsigned size,unsigned entry,unsigned medal,long long limit);
int NativeAdapter_DivisionConfirmed(unsigned long long unit,int rename);
int NativeAdapter_UnitDisband(unsigned long long unit);
int NativeAdapter_UnitDisbanded(unsigned long long unit);
int NativeAdapter_UnitChangeTemplate(unsigned long long unit,unsigned templateIndex);
int NativeAdapter_UnitTemplateChanged(unsigned long long unit,unsigned templateIndex);
int NativeAdapter_FallbackCreate(unsigned armyIndex,const unsigned* provinces,unsigned count,unsigned* ordersBefore);
int NativeAdapter_FallbackCreated(unsigned armyIndex,unsigned ordersBefore);
int NativeAdapter_AreaDefenseCreate(unsigned armyIndex,unsigned settingsMask,const unsigned* states,unsigned count,unsigned* ordersBefore);
int NativeAdapter_AreaDefenseCreated(unsigned armyIndex,unsigned ordersBefore);
int NativeAdapter_FocusSignature(unsigned long long* signature);
int NativeAdapter_FocusJson(const char* path);
int NativeAdapter_FocusSelect(unsigned int focus);
int NativeAdapter_FocusSelected(unsigned int focus);
int NativeAdapter_ProductionSignature(unsigned long long* signature);
int NativeAdapter_ProductionJson(const char* path);
int NativeAdapter_ProductionAssign(unsigned int line,unsigned int factories);
int NativeAdapter_ProductionAssigned(unsigned int line,unsigned int factories);
int NativeAdapter_ConstructionSignature(unsigned long long* signature);
int NativeAdapter_ConstructionQueue(unsigned int location,unsigned int type);
int NativeAdapter_ConstructionQueued(unsigned int location,unsigned int type);
int NativeAdapter_ConstructionJson(const char* path);
int NativeAdapter_ResearchSignature(unsigned long long* signature);
int NativeAdapter_ResearchJson(const char* path);
int NativeAdapter_ResearchStart(unsigned int slot,unsigned int technology);
int NativeAdapter_ResearchReplace(unsigned int slot,unsigned int technology);
int NativeAdapter_ResearchSelected(unsigned int slot,unsigned int technology);
int NativeAdapter_ResearchCloseScreen(void);
int NativeAdapter_ResearchScreenClosed(void);
int NativeAdapter_PoliticsSignature(unsigned long long* out);
int NativeAdapter_PoliticsJson(const char* path,unsigned long long world,unsigned long long revision);
int NativeAdapter_PeacePending(void);
int NativeAdapter_PeaceSelect(unsigned target,unsigned state,unsigned long long world,unsigned long long revision);
int NativeAdapter_PeaceSubmit(unsigned long long world,unsigned long long revision);
int NativeAdapter_PeaceDone(unsigned long long world,unsigned long long revision);
int NativeAdapter_PeaceSubmitted(void);
int NativeAdapter_PeaceFinished(void);
int NativeAdapter_DiplomacyReady(void);
int NativeAdapter_DiplomacyImprove(unsigned target);
int NativeAdapter_DiplomacyImproved(unsigned target);
int NativeAdapter_DiplomacyStopReady(void);
int NativeAdapter_DiplomacyStop(unsigned target);
int NativeAdapter_DiplomacyStopped(unsigned target);
int NativeAdapter_PoliticsSelect(unsigned index);
int NativeAdapter_PoliticsSelected(unsigned index);
int NativeAdapter_TimeRead(unsigned int* paused);
int NativeAdapter_TimeCanControl(void);
int NativeAdapter_TimePause(unsigned int desired);
int NativeAdapter_TimeSpeedFive(void);
int NativeAdapter_TimeArmHours(unsigned hours);
int NativeAdapter_CampaignLoadReady(void);
int NativeAdapter_CampaignLoad(unsigned slot);
int NativeAdapter_CampaignResume(void);
int NativeAdapter_CampaignSaveReady(void);
int NativeAdapter_CampaignSave(unsigned slot);
int NativeAdapter_LifecycleDiagnosticStart(void);
int NativeAdapter_LifecycleDiagnosticResign(void* handler);
int NativeAdapter_LifecycleDiagnosticBinding(void* handler,void** destructor);
int NativeAdapter_ReadPlayerCountry(unsigned int* country);
int NativeAdapter_GroupReady(int group);
unsigned int NativeAdapter_Symbol(int symbol);
unsigned int NativeAdapter_Field(int field);
const char* NativeAdapter_GroupDiagnostic(int group);
typedef struct NativeScriptTemplate {
    unsigned int vt, entryVt, factory, parse, eval, slots, allocation;
} NativeScriptTemplate;
int NativeAdapter_RegistryReady(void);
unsigned int NativeAdapter_RegistryRva(unsigned int symbol);
unsigned int NativeAdapter_StaticTokenCount(void);
const char* NativeAdapter_RegistryDiagnostic(void);

int NativeAdapter_DeploymentReady(void);
int NativeAdapter_DeploymentStart(unsigned int group,unsigned int line);
int NativeAdapter_DeploymentStarted(unsigned int group,unsigned int line);
int NativeAdapter_TrainingReady(void);
int NativeAdapter_TrainingStart(unsigned item,unsigned province);
int NativeAdapter_TrainingStarted(unsigned item,unsigned province);
int NativeAdapter_TradeManageReady(void);
int NativeAdapter_TradeAdjust(unsigned id,unsigned units);
int NativeAdapter_TradeReady(void);
int NativeAdapter_TradeImport(unsigned id,unsigned units);
int NativeAdapter_TradeImported(unsigned id,unsigned units);
int NativeAdapter_Initialize(void);
const char* NativeAdapter_Diagnostic(void);
void NativeAdapter_Report(const char* capability, int available, const char* reason);

int NativeAdapter_DeclarationOptions(const char* path,unsigned target,unsigned long long world,unsigned long long revision);
int NativeAdapter_DeclareWar(unsigned target,unsigned index,unsigned long long world,unsigned long long revision);
int NativeAdapter_WarDeclared(unsigned target);
int NativeAdapter_WarJustificationOptions(const char*,unsigned);
int NativeAdapter_WarJustifyState(unsigned,unsigned);
int NativeAdapter_WarJustificationStarted(unsigned);
int NativeAdapter_WarCancelJustification(unsigned);
int NativeAdapter_WarJustificationCancelled(unsigned);
void* NativeAdapter_DecisionObserverTarget(void);
void NativeAdapter_DecisionObserverReady(int);
void NativeAdapter_DecisionWorld(unsigned long long);
int NativeAdapter_ReadDecisionEvent(void*,unsigned*,unsigned long long*);
void NativeAdapter_RecordDecisionEvent(unsigned,unsigned long long,unsigned long long);
int NativeAdapter_DecisionDescribe(const char*,unsigned);
int NativeAdapter_DecisionSelect(unsigned,unsigned long long);
int NativeAdapter_DecisionSelected(unsigned,unsigned long long);
int NativeAdapter_NavyReturnHome(unsigned long long);
int NativeAdapter_NavyReturnIssued(unsigned long long);
int NativeAdapter_NavyRegionOptions(const char*,unsigned long long);
int NativeAdapter_NavyAddRegion(unsigned long long,unsigned);
int NativeAdapter_NavyRegionAdded(unsigned long long,unsigned);
int NativeAdapter_NavySetType(unsigned long long,unsigned);
int NativeAdapter_NavyTypeSet(unsigned long long,unsigned);
int NativeAdapter_AirRegionOptions(const char*,unsigned long long);
int NativeAdapter_AirAssignRegion(unsigned long long,unsigned);
int NativeAdapter_AirAssignedRegion(unsigned long long,unsigned);
int NativeAdapter_AirSetMission(unsigned long long,unsigned,unsigned);
int NativeAdapter_AirMissionSelected(unsigned long long,unsigned,unsigned);
int NativeAdapter_AirTraining(unsigned long long,unsigned);
int NativeAdapter_AirTrained(unsigned long long,unsigned);
int NativeAdapter_PoliticsSelectIdea(unsigned id);
int NativeAdapter_PoliticsIdeaSelected(unsigned id);
int NativeAdapter_PoliticsReplaceIdea(unsigned packed);
int NativeAdapter_PoliticsIdeaReplaced(unsigned packed);
int NativeAdapter_DoctrineUnlockGrand(unsigned grandId);
int NativeAdapter_DoctrineGrandUnlocked(unsigned grandId);
int NativeAdapter_DoctrineUnlockSub(unsigned packed);
int NativeAdapter_DoctrineSubUnlocked(unsigned packed);
int NativeAdapter_ProductionSetMio(unsigned packed);
int NativeAdapter_ProductionMioApplied(unsigned packed);
int NativeAdapter_ArmyCreateAll(unsigned* unassignedBefore);
int NativeAdapter_ArmyCreatedAll(unsigned unassignedBefore);
int NativeAdapter_ArmySplitHalf(unsigned army,unsigned* armiesBefore,unsigned* sizeBefore);
int NativeAdapter_ArmySplitCompleted(unsigned armiesBefore);
int NativeAdapter_LeaderPromote(unsigned leader);
int NativeAdapter_LeaderPromoted(unsigned leader);
int NativeAdapter_ArmyGroupCreate(unsigned army,unsigned* groupsBefore);
int NativeAdapter_ArmyGroupCreated(unsigned groupsBefore);
int NativeAdapter_ArmyGroupAssign(unsigned army,unsigned group);
int NativeAdapter_ArmyGroupAssigned(unsigned army,unsigned group);
int NativeAdapter_ArmyGroupLeaderAssign(unsigned group,unsigned leader);
int NativeAdapter_ArmyGroupLeaderAssigned(unsigned group,unsigned leader);
int NativeAdapter_ResearchHasIdleSlot(void);
int NativeAdapter_ResearchAutoClose(int onlyWhenFull);
int NativeAdapter_ResearchAssignScientist(unsigned facility,unsigned scientist);
int NativeAdapter_ResearchScientistAssigned(unsigned facility,unsigned scientist);
int NativeAdapter_LeaderRecruit(unsigned leaderType,unsigned* countBefore);
int NativeAdapter_LeaderRecruited(unsigned leaderType,unsigned countBefore);
int NativeAdapter_MapJson(const char* path);
int NativeAdapter_LocalizeJson(const char* requestPath,const char* outputPath);
int NativeAdapter_DiplomacyCallAlly(unsigned allyCountryId,unsigned enemyCountryId);
int NativeAdapter_DiplomacyCallAllyConfirmed(unsigned allyCountryId,unsigned enemyCountryId);
int NativeAdapter_FocusDescribe(const char* path,unsigned index);
int NativeAdapter_WorldJson(const char* path);
int NativeAdapter_MarketAid1201Ready(void);
int NativeAdapter_MarketJson(const char* path,unsigned long long world,unsigned long long revision);
int NativeAdapter_DiplomacySendAttache(unsigned targetId,unsigned modeFlag);
int NativeAdapter_DiplomacySendAttacheConfirmed(unsigned targetId,unsigned modeFlag);
int NativeAdapter_MarketRequestAccess(unsigned targetId,unsigned modeFlag);
int NativeAdapter_MarketRequestAccessConfirmed(unsigned targetId,unsigned modeFlag);
int NativeAdapter_DiplomacyRequestLendLease(unsigned donorId,unsigned archIndex);
int NativeAdapter_DiplomacyRequestLendLeaseConfirmed(unsigned donorId,unsigned archIndex);
int NativeAdapter_MarketPurchase(unsigned offerIndex,unsigned packedCivAndAmount,unsigned long long world,unsigned long long revision);
int NativeAdapter_MarketPurchaseConfirmed(void);
int NativeAdapter_EquipmentDesigner1201Ready(void);
int NativeAdapter_EquipmentDesignerJson(const char* path,unsigned long long world,unsigned long long revision);
int NativeAdapter_EquipmentCreateVariant(const char* specPath,const char* resultPath,int previewOnly,unsigned* variantsBefore);
int NativeAdapter_EquipmentVariantCreated(unsigned variantsBefore);
int NativeAdapter_PeaceSelectPuppet(unsigned target,unsigned state,unsigned long long world,unsigned long long revision);
int NativeAdapter_Occupation1201Ready(void);
int NativeAdapter_OccupationJson(const char* path,unsigned long long world,unsigned long long revision);
int NativeAdapter_OccupationSetLaw(unsigned targetCountryId,unsigned lawIndex);
int NativeAdapter_OccupationLawSetCheck(void);
int NativeAdapter_OccupationSetGarrisonTemplate(unsigned targetCountryId,unsigned templateIndex);
int NativeAdapter_OccupationGarrisonTemplateSetCheck(void);
int NativeAdapter_MioTraits1201Ready(void);
int NativeAdapter_MioObserveJson(const char* path,unsigned long long world,unsigned long long revision);
int NativeAdapter_MioUnlockTrait(unsigned mioIndex,unsigned traitIndex);
int NativeAdapter_MioTraitUnlockedCheck(void);
int NativeAdapter_SpecialProjectStart1201Ready(void);
int NativeAdapter_ResearchStartSpecialProject(unsigned facilityId,unsigned projectIndex);
int NativeAdapter_ResearchSpecialProjectStartedCheck(void);
int NativeAdapter_Intelligence1201Ready(void);
int NativeAdapter_IntelligenceJson(const char* path,unsigned long long world,unsigned long long revision);
int NativeAdapter_IntelligenceCreateAgency(void);
int NativeAdapter_IntelligenceAgencyCreatedCheck(void);
int NativeAdapter_IntelligenceUpgradeAgency(unsigned upgradeIndex);
int NativeAdapter_IntelligenceAgencyUpgradedCheck(void);
int NativeAdapter_IntelligenceRecruitOperative(unsigned candIndex,unsigned* opsBefore);
int NativeAdapter_IntelligenceOperativeRecruitedCheck(unsigned opsBefore);
int NativeAdapter_IntelligenceAssignOperativeMission(unsigned long long opRef,unsigned packedMissionAndTarget);
int NativeAdapter_IntelligenceOperativeMissionAssignedCheck(void);
int NativeAdapter_IntelligenceStartOperation(const char* specPath,unsigned* opsBefore);
int NativeAdapter_IntelligenceOperationStartedCheck(unsigned opsBefore);
int NativeAdapter_InvasionParadrop1201Ready(void);
int NativeAdapter_NavalInvasionCreate(unsigned armyIndex,unsigned originProv,const char* specPath);
int NativeAdapter_ParadropCreate(unsigned armyIndex,unsigned originProv,const char* specPath);
int NativeAdapter_InvasionOrParadropStep(void);
int NativeAdapter_PeaceSelectAction(unsigned param,unsigned stackableCode,unsigned long long world,unsigned long long revision);
int NativeAdapter_Autonomy1201Ready(void);
int NativeAdapter_PoliticsChangeSubjectAutonomy(unsigned subjectCid,unsigned actionKind);
int NativeAdapter_PoliticsSubjectAutonomyChangedCheck(void);
int NativeAdapter_IntelligenceSetDecryption(unsigned targetCid,unsigned enable);
int NativeAdapter_IntelligenceDecryptionSetCheck(void);
int NativeAdapter_IntelligenceActivateDecryption(unsigned targetCid);
int NativeAdapter_IntelligenceDecryptionActivatedCheck(void);
int NativeAdapter_Plan1CombatProd1201Ready(void);
int NativeAdapter_MilitaryActivateAbility(unsigned leaderIdx,unsigned abilityPacked);
int NativeAdapter_MilitaryAbilityActivatedCheck(void);
int NativeAdapter_MilitaryCancelTraining(unsigned conveyorIdx,unsigned lineIdxPlusOne);
int NativeAdapter_MilitaryTrainingCancelledCheck(void);
int NativeAdapter_MilitaryTemplateDuplicate(unsigned srcTemplateIdx);
int NativeAdapter_MilitaryTemplateDuplicatedCheck(void);
int NativeAdapter_MilitaryLeaderLearnTrait(unsigned leaderIdx,unsigned traitPoolIdx);
int NativeAdapter_MilitaryLeaderTraitLearnedCheck(void);
int NativeAdapter_ProductionSwapVariant(unsigned lineIdx,unsigned variantChoiceIdx);
int NativeAdapter_ProductionVariantSwappedCheck(void);
int NativeAdapter_ProductionSetConversion(unsigned lineIdx,unsigned enable);
int NativeAdapter_ProductionConversionSetCheck(void);
int NativeAdapter_MioSetPolicy(unsigned mioIdx,unsigned policyIdxOrReset);
int NativeAdapter_MioPolicySetCheck(void);
int NativeAdapter_Plan1NavyAirCon1201Ready(void);
int NativeAdapter_NavySetEngagement(unsigned long long tfId,unsigned rule);
int NativeAdapter_NavyEngagementSetCheck(void);
int NativeAdapter_NavySetRepairMode(unsigned long long tfId,unsigned packedSplitAndPrio);
int NativeAdapter_NavyRepairModeSetCheck(void);
int NativeAdapter_ProductionCreateNaval(unsigned variantChoiceIdx);
int NativeAdapter_ProductionNavalCreatedCheck(void);
int NativeAdapter_ProductionAssignDockyards(unsigned lineIdx,unsigned desired);
int NativeAdapter_ProductionDockyardsAssignedCheck(void);
int NativeAdapter_NavyRefitShip(unsigned long long tfId,unsigned packedShipAndVariant);
int NativeAdapter_NavyRefitShipCheck(void);
int NativeAdapter_AirDeployWing(unsigned stateId,unsigned packedCountAndVariant);
int NativeAdapter_AirWingDeployedCheck(void);
int NativeAdapter_AirRebaseWing(unsigned long long wingId,unsigned targetStateId);
int NativeAdapter_AirWingRebasedCheck(void);
int NativeAdapter_AirDisbandWing(unsigned long long wingId);
int NativeAdapter_AirWingDisbandedCheck(void);
int NativeAdapter_ConstructionQueueProvince(unsigned provinceId,unsigned buildingToken);
int NativeAdapter_ConstructionBuildRailway(unsigned targetLevel,const unsigned* provinces,unsigned count);
int NativeAdapter_ConstructionProvOrRailQueuedCheck(void);
int NativeAdapter_Plan1Diplo1201Ready(void);
int NativeAdapter_MarketSell1201Ready(void);
int NativeAdapter_DiplomacyFactionAction(unsigned targetCid,unsigned actionCode);
int NativeAdapter_DiplomacySendVolunteers(unsigned targetCid,unsigned airFlag,const char* optSpecPath);
int NativeAdapter_DiplomacyRecallVolunteers(unsigned targetCid);
int NativeAdapter_DiplomacySendLendLease(unsigned targetCid,const char* specPath);
int NativeAdapter_MarketSellEquipment(unsigned variantChoiceIdx,unsigned packedPriceAndQty);
int NativeAdapter_PoliticsReleaseNation(unsigned subjectCid,unsigned flags);
int NativeAdapter_PoliticsNationReleasedCheck(void);
int NativeAdapter_IntelligenceBecomeSpyMaster(void);
int NativeAdapter_IntelligenceSpyMasterConfirmedCheck(void);
int NativeAdapter_PeacePass(unsigned long long world,unsigned long long revision);
int NativeAdapter_PeacePassed(void);
int NativeAdapter_TestFastSimEnabled(void);
int NativeAdapter_TestFastSimBurst(unsigned maxHours,unsigned waitFlags,const NativeWaitWatch* watches,unsigned watchCount,unsigned maxBurstMs,unsigned* advancedOut,unsigned* stopReasonOut,unsigned long long* stopUnitOut,unsigned* lostProvOut,int* stopKindOut);
int NativeAdapter_TestFixtureConsoleEnabled(void);
int NativeAdapter_TestFixtureRunConsole(const char* cmdName,const char* const* argv,int argc,int* okOut,char* msgOut,unsigned msgCap);

#ifdef __cplusplus
}
#endif

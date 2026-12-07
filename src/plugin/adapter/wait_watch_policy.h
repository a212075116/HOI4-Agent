#ifndef HOI4_AGENT_WAIT_WATCH_POLICY_H
#define HOI4_AGENT_WAIT_WATCH_POLICY_H
static bool WaitWatchSupported(bool orgAvailable,bool combatAvailable,const NativeWaitWatch& watch) {
    return (!watch.combat || combatAvailable) && (watch.organization==AW_NO_ORG || orgAvailable);
}
#endif

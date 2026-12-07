"""Opt-in one-hour checkpoint waiting over the existing paused player session.

This is sampled waiting, NOT an in-flight native event interrupt. Each substep
uses normal action budgets/receipts and is deterministic controller execution.
"""
from attention_policy import AttentionPolicy


def _wait_with_attention(session, hours, units=(), *, checkpoint_queries=None, research_idle=True,
                        focus_idle=True, required_events=False):
    if type(hours) is not int or not 1 <= hours <= 24:
        raise ValueError("WAIT_HOURS_1_TO_24_REQUIRED")
    policy = AttentionPolicy(session.state, units, research_idle=research_idle,
                             focus_idle=focus_idle, required_events=required_events)
    result = dict(scope="sampled_one_hour_checkpoints_not_native_interrupt",
                  requested_hours=hours, advanced_hours=0, checks=[policy.initial],
                  controller_generated_substeps=True)
    for _ in range(hours):
        if result["checks"][-1]["should_stop"]:
            result["reason"] = "ATTENTION_REQUIRED"
            return result
        limit = session.limit_reason()
        if limit:
            result["reason"] = limit
            return result
        snapshot = session.state["snapshot"]
        observed_before = session.record.get("observed_hours", 0)
        reason = session.step(dict(turn=session.record["actions"] + 1, decision=dict(
            operation="time.advance", parameter=1, secondary=0,
            world=snapshot["world"]["incarnation"], action_revision=snapshot["action_revision"],
            reason="Deterministic substep of explicit attention wait; not a new model decision")), **({"_checkpoint_queries":checkpoint_queries} if checkpoint_queries is not None else {}))
        result["advanced_hours"] += session.record["observed_hours"] - observed_before if reason == "EVENT_REQUIRED" else 1
        result["checks"].append(policy.update(session.state))
        if result["checks"][-1]["should_stop"]:
            result["reason"] = "ATTENTION_REQUIRED"
            return result
        if reason:
            result["reason"] = reason
            return result
    result["reason"] = "WAIT_TARGET_REACHED"
    return result


def wait_with_attention(session,hours,units=(),*,research_idle=True,focus_idle=True,required_events=False,lean=False):
    if type(lean) is not bool:raise ValueError("BOOLEAN_LEAN_REQUIRED")
    queries=tuple(q for enabled,q in ((research_idle,"research.observe"),(focus_idle,"focus.observe"),
                 (required_events,"events.observe"),(bool(units),"military.observe")) if enabled) if lean else None
    try:
        result=_wait_with_attention(session,hours,units,checkpoint_queries=queries,research_idle=research_idle,
                                   focus_idle=focus_idle,required_events=required_events)
        result["checkpoint_capture"]="required_domains_only" if lean else "full"
        result["checkpoint_queries"]=list(queries) if queries is not None else None
        return result
    finally:
        if lean and session.state.get("capture_scope")=="attention_checkpoint":
            session.write("attention-final-checkpoint.json",session.state)
            session.refresh_full()

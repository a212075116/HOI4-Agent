"""Bounded JSON-lines model/player session. No model policy, shell, UI or game ownership."""
import argparse
import hashlib
import inspect
import json
import os
from pathlib import Path
import queue
import sys
import threading
import time
from act import act,interruption_receipt_matches
from episode import capture,capture_attention,ATTENTION_QUERIES,project_snapshot_capabilities,validate_decision,validate_load_transition
from observe import observe
from research_observation import annotate_research_rates

PROTOCOL="hoi4-agent-player-session-v1"
MAX_INPUT_BYTES=16384
MAX_BATCH_ACTIONS=16
import copy
from state_digest import build_digest
import division_commands
from batch_helpers import OPTION_RECEIPT_FIELDS,UNIT_ALLOWED_OPERATIONS,apply_optimistic_delta,validate_batch_list

def unique_object(pairs):
    value={}
    for key,item in pairs:
        if key in value:raise ValueError("DUPLICATE_JSON_KEY")
        value[key]=item
    return value

def parse_message(raw):
    if len(raw.encode("utf-8"))>MAX_INPUT_BYTES:raise ValueError("INPUT_TOO_LARGE")
    value=json.loads(raw,object_pairs_hook=unique_object,parse_constant=lambda _:(_ for _ in ()).throw(ValueError("NONFINITE_JSON")))
    if not isinstance(value,dict):raise ValueError("MESSAGE_OBJECT_REQUIRED")
    json.dumps(value,ensure_ascii=False).encode("utf-8")
    return value

def _event_observable(state):
    events=state.get("events",{})
    if not isinstance(events,dict) or events.get("available") is not True or events.get("complete") is not True:return False
    rows=events.get("events");count=events.get("pending_count")
    ev_caps=state.get("snapshot",{}).get("capabilities",{}).get("events",{})
    choice=ev_caps.get("choose_available")
    rows_valid=(type(count) is int and count>=0 and isinstance(rows,list) and len(rows)==count)
    if choice is True and rows_valid and count>0:return True
    popups=events.get("popups")
    dismiss=(events.get("dismiss_popup_available") is True or ev_caps.get("dismiss_popup_available") is True)
    return (events.get("popups_available") is True and dismiss and isinstance(popups,list) and len(popups)>0 and
            all(isinstance(p,dict) and type(p.get("id")) is int for p in popups) and
            rows_valid and (count==0 or choice is True))

def cancel_outcome(state,unit):
    """A cleared order is not proof that a defending unit exited combat."""
    result={"operation":"military.cancel","unit":unit,"completion_scope":"goal_current_no_destination_observed_not_combat_exit","combat_exit_observed":None}
    military=state.get("military",{}) if isinstance(state,dict) else {}
    rows=military.get("units") if isinstance(military,dict) else None
    if not isinstance(rows,list):return result
    found=[row for row in rows if isinstance(row,dict) and row.get("id")==unit]
    if len(found)!=1:return result
    combat=found[0].get("combat")
    if isinstance(combat,dict) and combat.get("available") is True and type(combat.get("memberships")) is int and combat["memberships"]>=0:
        result["combat_exit_observed"]=combat["memberships"]==0
    return result

def interruption_timing(receipt,observed_hours,observed_after_raw):
    """Expose measured counter differences without guessing when an event was enqueued."""
    result={"hour_checks":None,"observed_minus_hour_checks":None,"post_receipt_additional_hours":None,
            "scope":"counter_difference_not_event_onset"}
    if not isinstance(receipt,dict) or type(observed_hours) is not int or observed_hours<0 or type(observed_after_raw) is not int:return result
    wait=receipt.get("wait");checks=wait.get("hour_checks") if isinstance(wait,dict) else None
    if type(checks) is int and 0<=checks<=observed_hours:
        result["hour_checks"]=checks;result["observed_minus_hour_checks"]=observed_hours-checks
    native_after=receipt.get("after_raw")
    if type(native_after) is int and observed_after_raw-native_after in (0,1):
        result["post_receipt_additional_hours"]=observed_after_raw-native_after
    return result

def continue_after_interruption(code,state,receipt=None,attention=None):
    if code=="PEACE_REQUIRED":return True
    if not isinstance(state,dict):return False
    if code=="EVENT_REQUIRED":return _event_observable(state)
    if code!="ATTENTION_REQUIRED" or not isinstance(receipt,dict):return False
    wait=receipt.get("wait",{});mask=wait.get("reason_mask") if isinstance(wait,dict) else None
    if type(mask) is not int or not 1<=mask<=127:return False
    if attention is None:attention={"research_idle":True,"focus_idle":True,"required_events":True,"units":[]}
    if not isinstance(attention,dict):return False
    if mask&64 and attention.get("watch_territory_loss") is not True:return False
    if mask&1:
        research=state.get("research",{});slots=research.get("slots") if isinstance(research,dict) else None
        if (attention.get("research_idle") is not True or not isinstance(slots,list) or
            type(research.get("slot_count")) is not int or research["slot_count"]!=len(slots) or
            not any(isinstance(slot,dict) and slot.get("technology_id")==0 for slot in slots)):return False
    if mask&2:
        focus=state.get("focus",{})
        if attention.get("focus_idle") is not True or not isinstance(focus,dict) or "current" not in focus or focus["current"] is not None:return False
    if mask&4 and (attention.get("required_events") is not True or not _event_observable(state)):return False
    if mask&32:
        watches=attention.get("units");military=state.get("military",{});units=military.get("units") if isinstance(military,dict) else None
        if (mask&24 or not isinstance(watches,list) or not isinstance(units,list) or
            military.get("scope")!="own_country_owned_and_controlled_land_divisions"):return False
        selected=wait.get("unit")
        if not any(isinstance(w,dict) and w.get("unit")==selected for w in watches):return False
        if any(not isinstance(row,dict) or not isinstance(row.get("id"),str) for row in units):return False
        ids=[row["id"] for row in units]
        if len(set(ids))!=len(ids) or selected in ids:return False
    if mask&24:
        watches=attention.get("units");military=state.get("military",{});units=military.get("units") if isinstance(military,dict) else None
        if not isinstance(watches,list) or not isinstance(units,list):return False
        observed={row.get("id"):row for row in units if isinstance(row,dict) and isinstance(row.get("id"),str)}
        watched=[(watch,observed.get(watch.get("unit"))) for watch in watches if isinstance(watch,dict) and isinstance(watch.get("unit"),str)]
        if not any(watch.get("unit")==wait.get("unit") and row is not None for watch,row in watched):return False
        if mask&8 and not any(watch.get("combat") is True and isinstance(row,dict) and isinstance(row.get("combat"),dict) and row["combat"].get("available") is True and type(row["combat"].get("memberships")) is int and row["combat"]["memberships"]>0 for watch,row in watched):return False
        if mask&16 and not any(type(watch.get("organization_below_raw")) is int and isinstance(row,dict) and isinstance(row.get("readiness"),dict) and row["readiness"].get("available") is True and type(row["readiness"].get("organization_ratio_raw")) is int and row["readiness"]["organization_ratio_raw"]<watch["organization_below_raw"] for watch,row in watched):return False
    return True

class PlayerSession:
    def __init__(self,host,pid,output,max_actions=12,max_hours=720,max_seconds=600,*,allow_campaign_load=False,emit="full"):
        if type(allow_campaign_load) is not bool:raise ValueError("BOOLEAN_LOAD_POLICY_REQUIRED")
        self.allow_campaign_load=allow_campaign_load
        for v,cap in ((max_actions,1000000),(max_hours,10000000),(max_seconds,8640000)):
            if v is not None and (type(v) is not int or v<1 or v>cap):raise ValueError("INVALID_BUDGET")
        self.host=Path(host).resolve();self.pid=pid;self.output=Path(output).resolve()
        if self.output.exists():raise ValueError("FRESH_REPORT_REQUIRED")
        self.output.mkdir(parents=True);self.started=time.monotonic();self.deadline=None if max_seconds is None else self.started+max_seconds
        self.state=capture(self.host,pid);self.identity=self.pin(self.state["snapshot"])
        from strategic_planner import ensure_strategic_plan
        self.record=dict(protocol=PROTOCOL,pid=pid,host=str(self.host),identity=self.identity,initial_identity=self.identity,world_transitions=[],limits=dict(actions=max_actions,hours=max_hours,seconds=max_seconds),actions=0,charged_hours=0,observed_hours=0,steps=[],status="running",paused_confirmed=False,strategic_plan=ensure_strategic_plan(self.state))
        if emit not in ("full","reference","digest"):raise ValueError("INVALID_EMIT_MODE")
        self.emit_mode=emit;self.record["host_policy"]={"allow_campaign_load":self.allow_campaign_load}
        self.prev_state=None;self.last_digest=None;self.last_stale_context=None;self.last_native_failure=None
        self.save_state();self.persist()
    def _record_stale_context(self,fresh,*,caught_local_rejection=None):
        snap=self.state.get("snapshot") if isinstance(self.state,dict) else {}
        snap=snap if isinstance(snap,dict) else {}
        self.last_stale_context={
            "expected_world":(snap.get("world") or {}).get("incarnation"),
            "actual_world":(fresh.get("world") or {}).get("incarnation") if isinstance(fresh,dict) else None,
            "expected_action_revision":snap.get("action_revision"),
            "actual_action_revision":fresh.get("action_revision") if isinstance(fresh,dict) else None,
            **({"caught_local_rejection":caught_local_rejection} if caught_local_rejection else {}),
        }
    @staticmethod
    def pin(snapshot):
        if not isinstance(snapshot,dict) or not snapshot.get("world"):raise ValueError("WORLD_NOT_LOADED_OR_IN_MAIN_MENU")
        if snapshot.get("mode")!="singleplayer":raise ValueError("SINGLEPLAYER_WORLD_REQUIRED")
        return dict(session=snapshot["session"],world=snapshot["world"])
    def write(self,name,value):
        target=self.output/name;temp=target.with_suffix(target.suffix+".tmp")
        temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf-8");os.replace(temp,target)
    def persist(self):self.write("session.json",self.record)
    def save_state(self):
        index=len(getattr(self,"record",{}).get("steps",[]))
        path=self.output/("state-%04d.json"%index)
        self.write(path.name,self.state);self.state_path=path
        if getattr(self,"emit_mode","full")=="digest":
            self.last_digest=build_digest(self.state,self.prev_state)
            self.write("digest-%04d.json"%index,self.last_digest)
        else:
            self.last_digest=None
    def event(self):
        s=self.state["snapshot"];limits=self.record["limits"]
        rem_actions=None if limits["actions"] is None else limits["actions"]-self.record["actions"]
        rem_hours=None if limits["hours"] is None else limits["hours"]-self.record["charged_hours"]
        payload=dict(protocol=PROTOCOL,event="observation",turn=self.record["actions"]+1,world=s["world"]["incarnation"],action_revision=s["action_revision"],remaining=dict(actions=rem_actions,hours=rem_hours),state_path=str(self.state_path),state_sha256=hashlib.sha256(self.state_path.read_bytes()).hexdigest())
        if getattr(self,"emit_mode","full")=="digest":
            payload["digest"]=self.last_digest if self.last_digest is not None else build_digest(self.state,self.prev_state)
        return payload
    def limit_reason(self):
        if self.record["limits"]["actions"] is not None and self.record["actions"]>=self.record["limits"]["actions"]:return "ACTION_BUDGET_EXHAUSTED"
        if self.record["limits"]["hours"] is not None and self.record["charged_hours"]>=self.record["limits"]["hours"]:return "GAME_HOUR_BUDGET_EXHAUSTED"
        if self.deadline is not None and time.monotonic()>=self.deadline:return "WALL_BUDGET_EXHAUSTED"
        return None
    def refresh_full(self):
        state=capture(self.host,self.pid)
        if self.pin(state["snapshot"])!=self.identity:raise ValueError("WORLD_CHANGED_DURING_FULL_REFRESH")
        if isinstance(self.state,dict):
            snap_prev=self.state.get("snapshot") or {}
            snap_after=state.get("snapshot") or {}
            same_snap=all(snap_prev.get(k)==snap_after.get(k) for k in ("session","world","action_revision"))
            for _rk,cache_key in OPTION_RECEIPT_FIELDS.values():
                cached_val=self.state.get(cache_key)
                if isinstance(cached_val,dict) and cache_key not in state:
                    ctx=cached_val.get("context") if isinstance(cached_val.get("context"),dict) else cached_val
                    if ("action_revision" in ctx and all(ctx.get(k)==snap_after.get(k) for k in ("session","world","action_revision") if k in ctx)) or ("action_revision" not in ctx and same_snap):
                        state[cache_key]=copy.deepcopy(cached_val)
        from strategic_planner import sync_completed_focus
        self.record["strategic_plan"]=sync_completed_focus(self.state,state)
        self.prev_state=self.state;self.state=state;self.last_stale_context=None;self.save_state();self.persist()
    def _dispatch_one(self,turn,decision_payload,decision,operation,parameter,secondary,fresh,*,checkpoint_queries=None,batch_index=None):
        hours=parameter if operation in ("time.advance","time.wait") else 0
        if self.record["limits"]["hours"] is not None and self.record["charged_hours"]+hours>self.record["limits"]["hours"]:raise ValueError("GAME_HOUR_BUDGET_EXCEEDED")
        step=dict(turn=turn,decision=decision,status="prepared",before_raw=fresh["state"]["date"]["raw"])
        if batch_index is not None:step["batch_index"]=batch_index
        self.record["actions"]+=1;self.record["charged_hours"]+=hours;self.record["steps"].append(step);self.persist()
        self.write("decision-%04d.json"%turn,decision_payload)
        def prepared(request):
            step["native_request"]=request;self.write("native-request-%04d.json"%turn,request);self.persist()
        started=time.monotonic()
        native_operation="time.wait" if operation=="time.advance" and checkpoint_queries is None else operation
        step["native_operation"]=native_operation
        try:
            if operation in division_commands.OPERATIONS:
                # A failed or uncertain write must not leave a reusable quote.
                self.state.pop("division_options",None)
            receipt=act(self.host,self.pid,native_operation,parameter,snapshot=fresh,technology=secondary,on_request=prepared,**({"division_spec":decision["division_spec"]} if operation in division_commands.WRITES else {}),**({"selected_units":decision.get("selected_units")}if operation in ("military.offensive_create_selected","diplomacy.send_volunteers") and "selected_units" in decision else {}),**({"provinces":decision.get("provinces")}if operation in ("military.fallback_create","construction.build_railway")else {}),**({"states":decision.get("states")}if operation=="military.area_defense_create"else {}),**({"designer_spec":decision.get("designer_spec")}if operation=="equipment.create_variant"else {}),**({"intel_op_spec":decision.get("intel_op_spec")}if operation=="intelligence.start_operation"else {}),**({"invasion_spec":decision.get("invasion_spec")}if operation in ("military.naval_invasion_create","military.paradrop_create")else {}),**({"send_ll_spec":decision.get("send_ll_spec")}if operation=="diplomacy.send_lend_lease"else {}),**({"attention":decision.get("attention")} if native_operation=="time.wait" else {}),**({"unit":decision.get("unit")} if operation in UNIT_ALLOWED_OPERATIONS else {}))
            step["receipt"]=receipt;step["status"]="receipt_received";self.write("receipt-%04d.json"%turn,receipt);self.persist()
            interrupted=operation in ("time.advance","time.wait") and receipt["code"] in ("EVENT_REQUIRED","ATTENTION_REQUIRED","PEACE_REQUIRED") and receipt.get("paused") is True and receipt["status"] in ("completed","rejected")
            if not interrupted and (receipt["status"]!="completed" or receipt["code"]!="OK"):
                self.last_native_failure={
                    "operation":operation,
                    "parameter":parameter,
                    "secondary":secondary,
                    "code":receipt["code"],
                    **({"unit":decision.get("unit")} if decision.get("unit") else {}),
                    **({"batch_index":batch_index} if batch_index is not None else {}),
                }
                raise ValueError("NATIVE_ACTION_NOT_CONFIRMED:"+receipt["code"])
        except BaseException as error:
            step["status"]="failed_no_resend";step["error"]=str(error);step["elapsed_ms"]=round((time.monotonic()-started)*1000);self.persist();raise
        step["elapsed_ms"]=round((time.monotonic()-started)*1000)
        return step,receipt,hours,interrupted
    def _finish_capture(self,executed,fresh_start,total_hours,option_caches,*,campaign_load=False,checkpoint_queries=None):
        last_step,last_receipt,last_hours,last_interrupted=executed[-1]
        try:
            after=capture(self.host,self.pid) if checkpoint_queries is None else capture_attention(self.host,self.pid,checkpoint_queries)
            if campaign_load:
                transition=validate_load_transition(fresh_start,after["snapshot"],last_receipt)
                self.identity=self.pin(after["snapshot"]);self.record["identity"]=self.identity
                transition["turn"]=last_step["turn"];self.record["world_transitions"].append(transition);last_step["world_transition"]=transition
                delta=0 # Restoring earlier time never refunds the cumulative simulation budget.
            else:
                if self.pin(after["snapshot"])!=self.identity:raise ValueError("WORLD_CHANGED_AFTER_ACTION_DO_NOT_RETRY")
                delta=after["snapshot"]["state"]["date"]["raw"]-fresh_start["state"]["date"]["raw"]
                if delta<0 or (delta>total_hours if last_interrupted else delta!=total_hours):raise ValueError("UNEXPECTED_GAME_TIME_DELTA")
                if last_interrupted and (last_receipt.get("before_raw")!=last_step["before_raw"] or not interruption_receipt_matches(last_receipt,last_step["before_raw"],after["snapshot"]["state"]["date"]["raw"],last_step["decision"].get("parameter",0)) or last_receipt.get("world")!=after["snapshot"]["world"]["incarnation"]):raise ValueError("INTERRUPTION_RECEIPT_MISMATCH")
            if last_interrupted and last_receipt.get("after_raw")!=after["snapshot"]["state"]["date"]["raw"]:
                last_step["stop_reconciliation"]=dict(native_after_raw=last_receipt["after_raw"],observed_after_raw=after["snapshot"]["state"]["date"]["raw"],additional_observed_hours=1,scope="bounded_post_receipt_interruption_hour_not_receipt_rewrite")
            if not campaign_load and delta>0 and any(st["decision"].get("operation") in ("time.advance","time.wait") for st,_,_,_ in executed):
                annotate_research_rates(self.state,after,delta)
            if last_interrupted:
                wait=last_receipt.get("wait",{})
                after["interruption"]=dict(code=last_receipt["code"],reason_mask=wait.get("reason_mask",0),unit=wait.get("unit","0000000000000000"),requested_hours=last_hours,observed_hours=delta,
                    timing=interruption_timing(last_receipt,delta,after["snapshot"]["state"]["date"]["raw"]))
                if wait.get("reason_mask",0)&32:after["interruption"]["watch_unit_unavailable"]=True
                if wait.get("reason_mask",0)&64:after["interruption"]["territory_lost"]=True
                if wait.get("territory_lost_province"):after["interruption"]["territory_lost_province"]=wait.get("territory_lost_province")
            last_step["interrupted"]=last_interrupted
            for st,_,_,_ in executed:
                if st["decision"].get("operation")=="military.cancel":
                    after["action_outcome"]=cancel_outcome(after,st["decision"].get("unit"))
            if "division_options" in option_caches:
                division_commands.validate_division_quote(option_caches["division_options"],after["snapshot"],
                                                          last_step["decision"]["unit"])
            after.update(option_caches)
            from strategic_planner import sync_completed_focus
            self.record["strategic_plan"]=sync_completed_focus(self.state,after)
            self.record["observed_hours"]+=delta;self.prev_state=self.state;self.state=after;self.save_state()
            after_raw=after["snapshot"]["state"]["date"]["raw"]
            for st,_,_,_ in executed:st["status"]="observed";st["after_raw"]=after_raw
            if last_interrupted:
                # Keep the full reservation on errors; refund only a confirmed unused interval.
                last_step["released_unused_hours"]=last_hours-(after_raw-last_step["before_raw"])
                self.record["charged_hours"]-=last_step["released_unused_hours"]
        except BaseException as error:
            last_step["status"]="failed_no_resend";last_step["error"]=str(error);raise
        finally:
            self.persist()
        return last_receipt["code"] if last_interrupted else self.limit_reason()
    def _observe_fresh(self,max_stale_attempts=60):
        """Read shared-memory snapshot, waiting briefly if a heavy synchronous op delayed a frame."""
        for attempt in range(max_stale_attempts):
            try:return observe(self.pid)
            except ValueError as error:
                if str(error)!="SNAPSHOT_STALE" or attempt==max_stale_attempts-1:raise
                time.sleep(.05)
    def _step_batch(self,message,*,_checkpoint_queries=None,_recover_substep=None,_check_substep=None):
        if _checkpoint_queries is not None:raise ValueError("BATCH_UNSUPPORTED_IN_ATTENTION_CHECKPOINT")
        if type(message.get("turn")) is not int or message["turn"]!=self.record["actions"]+1:raise ValueError("TURN_MISMATCH")
        reason=self.limit_reason()
        if reason:raise ValueError(reason)
        batch=message.get("batch")
        snap0=self.state["snapshot"]
        validate_batch_list(self,batch,snap0["world"]["incarnation"],snap0["action_revision"])
        working_state=copy.deepcopy(self.state)
        fresh0=self._observe_fresh()
        if self.pin(fresh0)!=self.identity:raise ValueError("SESSION_WORLD_CHANGED")
        if not fresh0.get("time",{}).get("paused"):raise ValueError("EXTERNAL_UNPAUSE")
        if fresh0["action_revision"]!=snap0["action_revision"]:
            self._record_stale_context(fresh0);raise ValueError("OBSERVATION_STALE_NO_RESEND")
        executed=[];total_hours=0;option_caches={}
        for idx,decision in enumerate(batch):
            if idx==0:
                fresh=fresh0;working_decision=decision
                op,param,sec=validate_decision(working_state,working_decision)
            else:
                fresh=self._observe_fresh()
                if self.pin(fresh)!=self.identity:raise ValueError("SESSION_WORLD_CHANGED")
                if not fresh.get("time",{}).get("paused"):raise ValueError("EXTERNAL_UNPAUSE")
                working_state["snapshot"]=fresh
                project_snapshot_capabilities(working_state)
                working_decision=dict(decision,action_revision=fresh["action_revision"])
                try:
                    op,param,sec=validate_decision(working_state,working_decision)
                    if _check_substep is not None:
                        _check_substep(working_state,working_decision)
                except ValueError as error:
                    if executed:
                        self._finish_capture(executed,fresh0,total_hours,option_caches)
                    if _recover_substep is not None:
                        return _recover_substep(idx,working_state,decision,error,len(executed),len(batch))
                    raise
            turn=self.record["actions"]+1
            try:
                step,receipt,hours,interrupted=self._dispatch_one(turn,dict(turn=turn,batch_index=idx,decision=decision),working_decision,op,param,sec,fresh,batch_index=idx)
            except BaseException:
                if isinstance(self.last_native_failure,dict):
                    self.last_native_failure["completed_in_batch"]=len(executed)
                    self.last_native_failure["skipped_remaining"]=max(0,len(batch)-idx-1)
                raise
            executed.append((step,receipt,hours,interrupted));total_hours+=hours
            if op in OPTION_RECEIPT_FIELDS and receipt.get("code")=="OK":
                rk,sk=OPTION_RECEIPT_FIELDS[op];option_caches[sk]=receipt[rk]
            if interrupted:break
            if idx<len(batch)-1:apply_optimistic_delta(working_state,op,param,sec,unit=working_decision.get("unit"))
        result=self._finish_capture(executed,fresh0,total_hours,option_caches)
        last_step,last_receipt,_,last_interrupted=executed[-1]
        return (None if continue_after_interruption(last_receipt["code"],self.state,last_receipt,last_step["decision"].get("attention")) else last_receipt["code"]) if last_interrupted else result
    def step(self,message,*,_checkpoint_queries=None,_recover_substep=None,_check_substep=None):
        self.last_stale_context=None;self.last_native_failure=None
        if _checkpoint_queries is not None:
            decision=message.get("decision",{})
            if (not isinstance(_checkpoint_queries,tuple) or len(set(_checkpoint_queries))!=len(_checkpoint_queries) or
                    any(q not in ATTENTION_QUERIES for q in _checkpoint_queries) or
                    decision.get("operation")!="time.advance" or decision.get("parameter")!=1):
                raise ValueError("ATTENTION_CHECKPOINT_REQUIRES_ONE_HOUR")
        elif self.state.get("capture_scope")=="attention_checkpoint":
            raise ValueError("FULL_OBSERVATION_REQUIRED")
        if set(message)-{"turn","decision","batch","stop"}:raise ValueError("UNKNOWN_MESSAGE_FIELD")
        if sum(k in message for k in ("decision","batch","stop"))!=1:raise ValueError("CONFLICTING_MESSAGE_MODE")
        if "batch" in message:return self._step_batch(message,_checkpoint_queries=_checkpoint_queries,_recover_substep=_recover_substep,_check_substep=_check_substep)
        if type(message.get("turn")) is not int or message["turn"]!=self.record["actions"]+1:raise ValueError("TURN_MISMATCH")
        if "stop" in message:
            if not isinstance(message["stop"],str) or not 0<len(message["stop"])<=2000:raise ValueError("INVALID_STOP")
            self.record["model_stop"]=message["stop"];return "MODEL_STOP"
        reason=self.limit_reason()
        if reason:raise ValueError(reason)
        if self.deadline is not None and self.deadline-time.monotonic()<130:raise ValueError("INSUFFICIENT_WALL_BUDGET_FOR_NATIVE_DEADLINE")
        decision=message.get("decision");operation,parameter,secondary=validate_decision(self.state,decision)
        if operation=="campaign.load" and not self.allow_campaign_load:raise ValueError("CAMPAIGN_LOAD_DISABLED_IN_PLAY_SESSION")
        if type(decision.get("world")) is not int or type(decision.get("action_revision")) is not int:raise ValueError("INTEGER_CONTEXT_REQUIRED")
        if not isinstance(decision.get("reason"),str) or not 0<len(decision["reason"])<=2000:raise ValueError("DECISION_REASON_REQUIRED")
        if "unit" in decision and operation not in UNIT_ALLOWED_OPERATIONS:raise ValueError("UNIT_FIELD_NOT_ALLOWED")
        hours=parameter if operation in ("time.advance","time.wait") else 0
        if self.record["limits"]["hours"] is not None and self.record["charged_hours"]+hours>self.record["limits"]["hours"]:raise ValueError("GAME_HOUR_BUDGET_EXCEEDED")
        fresh=self._observe_fresh()
        if self.pin(fresh)!=self.identity:raise ValueError("SESSION_WORLD_CHANGED")
        if not fresh.get("time",{}).get("paused"):raise ValueError("EXTERNAL_UNPAUSE")
        if fresh["action_revision"]!=self.state["snapshot"]["action_revision"]:
            self._record_stale_context(fresh);raise ValueError("OBSERVATION_STALE_NO_RESEND")
        step,receipt,hours,interrupted=self._dispatch_one(message["turn"],message,decision,operation,parameter,secondary,fresh,checkpoint_queries=_checkpoint_queries)
        option_caches={}
        if operation in OPTION_RECEIPT_FIELDS and receipt.get("code")=="OK":
            rk,sk=OPTION_RECEIPT_FIELDS[operation];option_caches[sk]=receipt[rk]
        result=self._finish_capture([(step,receipt,hours,interrupted)],fresh,hours,option_caches,campaign_load=(operation=="campaign.load"),checkpoint_queries=_checkpoint_queries)
        return (None if continue_after_interruption(receipt["code"],self.state,receipt,decision.get("attention")) else receipt["code"]) if interrupted else result
    def finish(self,reason):
        self.record.update(status="stopped",stop_reason=reason,elapsed_ms=round((time.monotonic()-self.started)*1000))
        try:
            s=self._observe_fresh()
            if self.pin(s)==self.identity:
                if not s.get("time",{}).get("paused"):
                    self.record["safety_pause_receipt"]=act(self.host,self.pid,"time.pause",snapshot=s)
                    s=self._observe_fresh()
                self.record["paused_confirmed"]=bool(s.get("time",{}).get("paused")) and self.pin(s)==self.identity
        except (OSError,ValueError,TimeoutError) as error:self.record["pause_check_error"]=str(error)
        self.persist()
        return dict(protocol=PROTOCOL,event="stopped",reason=reason,paused_confirmed=self.record["paused_confirmed"],actions=self.record["actions"],charged_hours=self.record["charged_hours"],observed_hours=self.record["observed_hours"],report=str(self.output/"session.json"))

def stdin_reader(inbox,stream,stop):
    while not stop.is_set():
        try:
            raw=stream.readline(MAX_INPUT_BYTES+1)
            terminal=not raw or len(raw.encode("utf-8"))>MAX_INPUT_BYTES
        except (OSError,UnicodeError,ValueError) as error:
            raw=("reader_error",str(error));terminal=True
        while not stop.is_set():
            try:inbox.put(raw,timeout=.1);break
            except queue.Full:continue
        if terminal:return

def main():
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="backslashreplace")
    if hasattr(sys.stdin,"reconfigure"):sys.stdin.reconfigure(encoding="utf-8",errors="strict")
    p=argparse.ArgumentParser(description="Bounded structured model session; stdin JSON decisions, stdout JSON events. No built-in policy or game launch/kill.")
    p.add_argument("--host",type=Path,required=True);p.add_argument("--pid",type=int,required=True);p.add_argument("--output",type=Path,required=True)
    p.add_argument("--max-actions",type=int,default=12);p.add_argument("--max-hours",type=int,default=720);p.add_argument("--max-seconds",type=int,default=600);p.add_argument("--decision-timeout",type=int,default=120);p.add_argument("--emit",choices=("full","reference","digest"),default="full");p.add_argument("--allow-campaign-load",action="store_true",help="Recovery sessions only; permits explicit save restoration, not natural simulation");a=p.parse_args()
    if not 1<=a.decision_timeout<=600:raise SystemExit("INVALID_DECISION_TIMEOUT")
    session=None;reason="INITIALIZATION_FAILED";reader_stop=None
    def emit(value):print(json.dumps(value,ensure_ascii=True),flush=True)
    try:
        session_kw=dict(allow_campaign_load=a.allow_campaign_load)
        sig=inspect.signature(PlayerSession).parameters
        if a.emit!="full" and ("emit" in sig or any(param.kind==inspect.Parameter.VAR_KEYWORD for param in sig.values())):session_kw["emit"]=a.emit
        session=PlayerSession(a.host,a.pid,a.output,a.max_actions,a.max_hours,a.max_seconds,**session_kw)
        inbox=queue.Queue(maxsize=1);reader_stop=threading.Event()
        threading.Thread(target=stdin_reader,args=(inbox,sys.stdin,reader_stop),daemon=True).start()
        while True:
            event=session.event()
            if a.emit=="full":event["observation"]=session.state
            emit(event)
            wait_t=a.decision_timeout if session.deadline is None else min(a.decision_timeout,max(.01,session.deadline-time.monotonic()))
            try:raw=inbox.get(timeout=wait_t)
            except queue.Empty:reason="WALL_BUDGET_EXHAUSTED" if (session.deadline is not None and time.monotonic()>=session.deadline) else "DECISION_TIMEOUT";break
            if isinstance(raw,tuple):reason="ERROR:INPUT_READ_FAILED:"+raw[1];break
            if not raw:reason="MODEL_EOF";break
            turn=session.record["actions"]+1;(session.output/("model-input-%04d.txt"%turn)).write_text(raw,encoding="utf-8")
            reason=session.step(parse_message(raw))
            if reason:break
    except (Exception,KeyboardInterrupt) as error:reason="ERROR:"+str(error)
    finally:
        if reader_stop is not None:reader_stop.set()
        if session is not None:emit(session.finish(reason))
        else:emit(dict(protocol=PROTOCOL,event="error",reason=reason))
    return 0 if reason in ("EVENT_REQUIRED","ATTENTION_REQUIRED","PEACE_REQUIRED","MODEL_STOP","MODEL_EOF","DECISION_TIMEOUT","ACTION_BUDGET_EXHAUSTED","GAME_HOUR_BUDGET_EXHAUSTED","WALL_BUDGET_EXHAUSTED") and session and session.record["paused_confirmed"] else 1
if __name__=="__main__":raise SystemExit(main())

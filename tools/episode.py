import argparse
import re
from order_options import validate_order_quote
import json
import time
from pathlib import Path
from act import act,encode_wait_config
from observe import observe
from campaign_slots import valid_slot
from production_observation import integrate_production_capability,validate_production_create
from research_observation import active_research_blocked_ids,is_research_candidate_eligible

QUERIES=("research.observe","construction.observe","production.observe","focus.observe","military.observe","inventory.observe","politics.observe","campaign.observe","events.observe")
VALID_GUARD_MODES=("advisory","guided")
ALLOWED={"events.accept_popup","construction.cancel","construction.queue_province","construction.build_railway","military.unit_disband","military.unit_change_template","military.fallback_create","military.area_defense_create","military.naval_invasion_create","military.paradrop_create","military.activate_ability","military.cancel_training","military.template_duplicate","military.leader_learn_trait","diplomacy.call_ally","diplomacy.faction_action","diplomacy.send_volunteers","diplomacy.recall_volunteers","diplomacy.send_lend_lease","military.leader_recruit","research.assign_scientist","research.start_special_project","military.army_create_all","military.army_split_half","military.leader_promote","military.army_group_create","military.army_group_assign","military.army_group_leader_assign","military.template_update","politics.select_idea","politics.replace_idea","politics.change_subject_autonomy","politics.release_nation","officer_corps.unlock_grand_doctrine","officer_corps.unlock_sub_doctrine","production.set_mio","production.swap_variant","production.set_conversion","production.create_naval","production.assign_dockyards","mio.observe","mio.unlock_trait","mio.set_policy","peace.select_take_state","peace.select_puppet","peace.select_action","peace.submit","peace.done","peace.pass","supply.set_motorization","military.order_options","military.offensive_create_selected","diplomacy.declaration_options","diplomacy.declare_war","military.plan_assign","diplomacy.cancel_justification","military.offensive_delete","military.offensive_options","military.offensive_create","military.plan_enable","military.plan_disable","military.frontline_options","military.frontline_create","military.frontline_delete","military.army_leader_options","military.army_leader_assign","military.army_training","military.army_assign","time.wait","time.pause","time.advance","research.start","research.replace","research.close_screen","construction.queue","production.create","production.assign","focus.select","military.redeploy","campaign.save","campaign.load","military.move","military.attack","military.cancel","politics.select_law","events.choose","events.dismiss_popup","politics.appoint_advisor","trade.import","trade.modify","trade.cancel","military.train","military.deploy","military.army_create","military.exercise","diplomacy.improve_relations","diplomacy.stop_improving","diplomacy.request_military_access","diplomacy.send_attache","diplomacy.request_market_access","diplomacy.request_lend_lease","market.observe","market.purchase","market.sell","equipment.designer_observe","equipment.create_variant","occupation.observe","occupation.set_law","occupation.set_garrison_template","intelligence.observe","intelligence.create_agency","intelligence.upgrade_agency","intelligence.recruit_operative","intelligence.assign_operative_mission","intelligence.start_operation","intelligence.set_decryption","intelligence.activate_decryption","intelligence.become_spymaster","air.training","air.assign_region","air.mission_enable","air.mission_disable","air.region_options","air.deploy_wing","air.rebase_wing","air.disband_wing","navy.fleet_region_options","navy.add_fleet_region","navy.set_mission","navy.return_home","navy.set_engagement","navy.set_repair_mode","navy.refit_ship","decisions.describe","decisions.select","diplomacy.justification_options","diplomacy.justify_state"}


def normalize_guard_mode(val,default="advisory"):
    """Normalize a guard_mode value onto ('advisory', 'guided'), or return default."""
    if isinstance(val,str):
        norm=val.strip().lower()
        if norm in VALID_GUARD_MODES:
            return norm
    return default


def effective_guard_mode(state):
    """Resolve effective guard mode from explicit guard_mode or legacy gate flags."""
    if not isinstance(state,dict):
        return "advisory"
    explicit=normalize_guard_mode(state.get("guard_mode"),default=None)
    if explicit is not None:
        return explicit
    plan=state.get("strategic_plan") if isinstance(state.get("strategic_plan"),dict) else {}
    if state.get("enforce_setup_alerts") is True or plan.get("gates_enabled") is True:
        return "guided"
    return "advisory"
def project_snapshot_capabilities(data):
    """Project derived singleplayer capabilities onto an observed snapshot."""
    integrate_production_capability(data)
    after=data.get("snapshot",{}) if isinstance(data,dict) else {}
    caps=after.get("capabilities")
    if not isinstance(caps,dict):return
    research=caps.get("research")
    replace=False
    close_screen=False
    assign_scientist=False
    start_special_project=False
    if isinstance(research,dict):
        res_data=data.get("research",{}) if isinstance(data.get("research"),dict) else {}
        replace=(res_data.get("replacement_available") is True and research.get("start_available") is True and after.get("mode")=="singleplayer")
        research["replace_available"]=replace
        close_screen=(res_data.get("close_screen_available") is True and res_data.get("tech_screen_open") is True and after.get("mode")=="singleplayer")
        research["close_screen_available"]=close_screen
        research["tech_screen_open"]=bool(res_data.get("tech_screen_open"))
        sp_data=res_data.get("special_projects") if isinstance(res_data.get("special_projects"),dict) else {}
        assign_scientist=(sp_data.get("available") is True and after.get("mode")=="singleplayer" and bool(sp_data.get("facilities")))
        start_special_project=(sp_data.get("available") is True and sp_data.get("start_project_supported") is True and after.get("mode")=="singleplayer" and bool(sp_data.get("facilities")))
        research["special_projects_available"]=bool(sp_data.get("available") is True)
        if sp_data.get("start_project_supported") is not None:
            research["start_special_project_available"]=start_special_project
    events_data=data.get("events",{}) if isinstance(data.get("events"),dict) else {}
    dismiss_popup=(
        events_data.get("popups_available") is True
        and events_data.get("dismiss_popup_available") is True
        and bool(events_data.get("popups"))
        and after.get("mode")=="singleplayer"
    )
    accept_popup=(
        events_data.get("popups_available") is True
        and events_data.get("accept_popup_available") is True
        and any(isinstance(p,dict) and p.get("can_accept") is True for p in (events_data.get("popups") or []))
        and after.get("mode")=="singleplayer"
    )
    events_cap=caps.get("events")
    if isinstance(events_cap,dict):
        events_cap["dismiss_popup_available"]=dismiss_popup
        events_cap["accept_popup_available"]=accept_popup
        events_cap["popup_count"]=len(events_data.get("popups") or [])
    actions_cap=caps.get("actions")
    allowed=actions_cap.get("allowed") if isinstance(actions_cap,dict) else None
    if not isinstance(allowed,list):return
    if replace and "research.replace" not in allowed:allowed.append("research.replace")
    if close_screen and "research.close_screen" not in allowed:allowed.append("research.close_screen")
    elif not close_screen and "research.close_screen" in allowed:allowed.remove("research.close_screen")
    if assign_scientist and "research.assign_scientist" not in allowed:allowed.append("research.assign_scientist")
    elif not assign_scientist and "research.assign_scientist" in allowed:allowed.remove("research.assign_scientist")
    if start_special_project and "research.start_special_project" not in allowed:allowed.append("research.start_special_project")
    elif not start_special_project and "research.start_special_project" in allowed:allowed.remove("research.start_special_project")
    if dismiss_popup and "events.dismiss_popup" not in allowed:allowed.append("events.dismiss_popup")
    elif not dismiss_popup and "events.dismiss_popup" in allowed:allowed.remove("events.dismiss_popup")
    if accept_popup and "events.accept_popup" not in allowed:allowed.append("events.accept_popup")
    elif not accept_popup and "events.accept_popup" in allowed:allowed.remove("events.accept_popup")
    con_dom=data.get("construction") if isinstance(data.get("construction"),dict) else {}
    can_cancel_con=(con_dom.get("cancel_available") is True and bool(con_dom.get("queue")) and after.get("mode")=="singleplayer" and actions_cap.get("reason")!="EVENT_CHOICE_ONLY")
    if can_cancel_con and "construction.cancel" not in allowed:allowed.append("construction.cancel")
    elif not can_cancel_con and "construction.cancel" in allowed:allowed.remove("construction.cancel")
    is_event_lock=(actions_cap.get("reason")=="EVENT_CHOICE_ONLY")
    prov_rail_avail=(con_dom.get("province_and_railway_supported") is True and after.get("mode")=="singleplayer" and not is_event_lock)
    for _cop in ("construction.queue_province","construction.build_railway"):
        if prov_rail_avail and _cop not in allowed:allowed.append(_cop)
        elif not prov_rail_avail and _cop in allowed:allowed.remove(_cop)
    pol_dom=data.get("politics") if isinstance(data.get("politics"),dict) else {}
    ideas_avail=(pol_dom.get("ideas_available") is True and after.get("mode")=="singleplayer" and not is_event_lock)
    doctrines_avail=(isinstance(pol_dom.get("doctrines"),dict) and pol_dom["doctrines"].get("available") is True and after.get("mode")=="singleplayer" and not is_event_lock)
    pol_cap=caps.get("politics")
    if isinstance(pol_cap,dict):
        if pol_dom.get("ideas_available") is not None:pol_cap["ideas_available"]=ideas_avail
        if isinstance(pol_dom.get("doctrines"),dict):pol_cap["doctrines_available"]=doctrines_avail
    for op in ("politics.select_idea","politics.replace_idea"):
        if ideas_avail and op not in allowed:allowed.append(op)
        elif not ideas_avail and op in allowed:allowed.remove(op)
    for op in ("officer_corps.unlock_grand_doctrine","officer_corps.unlock_sub_doctrine"):
        if doctrines_avail and op not in allowed:allowed.append(op)
        elif not doctrines_avail and op in allowed:allowed.remove(op)
    prd_dom=data.get("production") if isinstance(data.get("production"),dict) else {}
    mios_avail=(prd_dom.get("mios_available") is True and after.get("mode")=="singleplayer" and not is_event_lock)
    prd_cap=caps.get("production")
    if isinstance(prd_cap,dict) and prd_dom.get("mios_available") is not None:
        prd_cap["mios_available"]=mios_avail
    if mios_avail and "production.set_mio" not in allowed:allowed.append("production.set_mio")
    elif not mios_avail and "production.set_mio" in allowed:allowed.remove("production.set_mio")
    designer_avail=(prd_dom.get("designer_supported") is True and after.get("mode")=="singleplayer" and not is_event_lock)
    if isinstance(prd_cap,dict) and prd_dom.get("designer_supported") is not None:
        prd_cap["designer_supported"]=designer_avail
    for _dop in ("equipment.designer_observe","equipment.create_variant"):
        if designer_avail and _dop not in allowed:allowed.append(_dop)
        elif not designer_avail and _dop in allowed:allowed.remove(_dop)
    mio_traits_avail=(prd_dom.get("mio_traits_supported") is True and after.get("mode")=="singleplayer" and not is_event_lock)
    if isinstance(prd_cap,dict) and prd_dom.get("mio_traits_supported") is not None:
        prd_cap["mio_traits_supported"]=mio_traits_avail
    for _mop in ("mio.observe","mio.unlock_trait","mio.set_policy"):
        if mio_traits_avail and _mop not in allowed:allowed.append(_mop)
        elif not mio_traits_avail and _mop in allowed:allowed.remove(_mop)
    swap_conv_avail=(prd_dom.get("swap_convert_supported") is True and after.get("mode")=="singleplayer" and not is_event_lock)
    for _sop in ("production.swap_variant","production.set_conversion"):
        if swap_conv_avail and _sop not in allowed:allowed.append(_sop)
        elif not swap_conv_avail and _sop in allowed:allowed.remove(_sop)
    nav_prd_avail=(prd_dom.get("naval_production_supported") is True and after.get("mode")=="singleplayer" and not is_event_lock)
    for _nop in ("production.create_naval","production.assign_dockyards"):
        if nav_prd_avail and _nop not in allowed:allowed.append(_nop)
        elif not nav_prd_avail and _nop in allowed:allowed.remove(_nop)
    occ_avail=(pol_dom.get("occupation_supported") is True and after.get("mode")=="singleplayer" and not is_event_lock)
    if isinstance(pol_cap,dict) and pol_dom.get("occupation_supported") is not None:
        pol_cap["occupation_supported"]=occ_avail
    for _oop in ("occupation.observe","occupation.set_law","occupation.set_garrison_template"):
        if occ_avail and _oop not in allowed:allowed.append(_oop)
        elif not occ_avail and _oop in allowed:allowed.remove(_oop)
    intel_avail=(pol_dom.get("intelligence_supported") is True and after.get("mode")=="singleplayer" and not is_event_lock)
    if isinstance(pol_cap,dict) and pol_dom.get("intelligence_supported") is not None:
        pol_cap["intelligence_supported"]=intel_avail
    for _iop in ("intelligence.observe","intelligence.create_agency","intelligence.upgrade_agency","intelligence.recruit_operative","intelligence.assign_operative_mission","intelligence.start_operation","intelligence.set_decryption","intelligence.activate_decryption","intelligence.become_spymaster"):
        if intel_avail and _iop not in allowed:allowed.append(_iop)
        elif not intel_avail and _iop in allowed:allowed.remove(_iop)
    aut_avail=(pol_dom.get("autonomy_supported") is True and after.get("mode")=="singleplayer" and not is_event_lock)
    if isinstance(pol_cap,dict) and pol_dom.get("autonomy_supported") is not None:
        pol_cap["autonomy_supported"]=aut_avail
    if aut_avail and "politics.change_subject_autonomy" not in allowed:allowed.append("politics.change_subject_autonomy")
    elif not aut_avail and "politics.change_subject_autonomy" in allowed:allowed.remove("politics.change_subject_autonomy")
    rel_avail=(pol_dom.get("release_nation_supported") is True and after.get("mode")=="singleplayer" and not is_event_lock)
    if rel_avail and "politics.release_nation" not in allowed:allowed.append("politics.release_nation")
    elif not rel_avail and "politics.release_nation" in allowed:allowed.remove("politics.release_nation")
    p1_dip_avail=(pol_dom.get("plan1_diplomacy_supported") is True and after.get("mode")=="singleplayer" and not is_event_lock)
    for _p1op in ("diplomacy.faction_action","diplomacy.send_volunteers","diplomacy.recall_volunteers","diplomacy.send_lend_lease"):
        if p1_dip_avail and _p1op not in allowed:allowed.append(_p1op)
        elif not p1_dip_avail and _p1op in allowed:allowed.remove(_p1op)
    msell_avail=(pol_dom.get("market_sell_supported") is True and after.get("mode")=="singleplayer" and not is_event_lock)
    if msell_avail and "market.sell" not in allowed:allowed.append("market.sell")
    elif not msell_avail and "market.sell" in allowed:allowed.remove("market.sell")
    if actions_cap.get("available") is not True or after.get("mode")!="singleplayer":return
    ng=caps.get("native_groups") or {}
    restricted=(ng.get("bridge") is False and ng.get("diag") is True)
    pol_dom_pre=data.get("politics") if isinstance(data.get("politics"),dict) else {}
    dip_dom_pre=pol_dom_pre.get("diplomacy") if isinstance(pol_dom_pre.get("diplomacy"),dict) else {}
    dip_sup_pre=set(dip_dom_pre.get("supported_actions") or ()) if dip_dom_pre.get("available") is True else set()
    has_1201_market_aid=bool(dip_sup_pre & {"market.observe","diplomacy.send_attache","diplomacy.request_market_access","diplomacy.request_lend_lease"})
    blocked_restricted=frozenset({"time.advance"}|{op for op in ("diplomacy.improve_relations","diplomacy.stop_improving","diplomacy.request_military_access") if not (has_1201_market_aid and op in dip_sup_pre)})
    def add_ops(ops):
        if not isinstance(ops,list):return
        for op in ops:
            if isinstance(op,str) and (not restricted or op not in blocked_restricted) and op not in allowed:
                allowed.append(op)
    res_dom=data.get("research") if isinstance(data.get("research"),dict) else {}
    tw=res_dom.get("time_wait") if isinstance(res_dom.get("time_wait"),dict) else {}
    if tw.get("available") is True:add_ops(tw.get("supported_actions"))
    mil_dom=data.get("military") if isinstance(data.get("military"),dict) else {}
    for sub in ("armies","ordinary_orders","supply_nodes","air","navy"):
        dom=mil_dom.get(sub) if isinstance(mil_dom.get(sub),dict) else {}
        if dom.get("available") is True:add_ops(dom.get("supported_actions"))
    tr_dom=mil_dom.get("training") if isinstance(mil_dom.get("training"),dict) else {}
    tmpl_edit_avail=(tr_dom.get("template_edit_available") is True and after.get("mode")=="singleplayer")
    tr_cap=caps.get("training") if isinstance(caps.get("training"),dict) else {}
    if isinstance(tr_cap,dict) and tr_dom.get("template_edit_available") is not None:
        tr_cap["template_edit_available"]=tmpl_edit_avail
    if tr_cap.get("available") is True:
        if tr_cap.get("start_available") is True:add_ops(["military.train"])
        if tr_cap.get("deploy_available") is True:add_ops(["military.deploy"])
    if tmpl_edit_avail and "military.template_update" not in allowed:allowed.append("military.template_update")
    elif not tmpl_edit_avail and "military.template_update" in allowed:allowed.remove("military.template_update")
    mil_cap=caps.get("military") if isinstance(caps.get("military"),dict) else {}
    if mil_cap.get("exercise_available") is True and mil_cap.get("full_unit_id_actions") is True:
        add_ops(["military.army_create","military.exercise"])
    pol_dom=data.get("politics") if isinstance(data.get("politics"),dict) else {}
    for sub in ("decisions","diplomacy"):
        dom=pol_dom.get(sub) if isinstance(pol_dom.get(sub),dict) else {}
        if dom.get("available") is True:add_ops(dom.get("supported_actions"))
    peace=pol_dom.get("peace") if isinstance(pol_dom.get("peace"),dict) else {}
    if peace.get("available") is True and peace.get("pending") is True:add_ops(peace.get("supported_actions"))
    elif isinstance(peace,dict) and peace.get("pending") is False:
        allowed[:]=[op for op in allowed if not op.startswith("peace.")]
    if restricted:
        allowed[:]=[op for op in allowed if op not in blocked_restricted]


def _capture_once(host,pid,queries=QUERIES):
    before=observe(pid)
    if not before.get("world") or not isinstance(before.get("time"),dict):
        raise ValueError("WORLD_NOT_LOADED_OR_IN_MAIN_MENU:status="+str(before.get("status")))
    if not before.get("time",{}).get("paused"):raise ValueError("PAUSED_OBSERVATION_REQUIRED")
    data={}
    for query in queries:
        if query=="events.observe" and not before.get("capabilities",{}).get("events",{}).get("available"):
            data["events"]=dict(available=False,reason="EVENTS_BINDING_OR_SCOPE_OR_CONTEXT_UNAVAILABLE");continue
        if query=="campaign.observe" and not before.get("capabilities",{}).get("campaign",{}).get("catalog_available"):
            data["campaign"]=dict(available=False,reason="CAMPAIGN_CATALOG_UNAVAILABLE");continue
        if query=="politics.observe" and not before.get("capabilities",{}).get("politics",{}).get("available"):
            data["politics"]=dict(available=False,reason="POLITICS_BINDING_UNAVAILABLE");continue
        if query=="inventory.observe" and not before.get("capabilities",{}).get("inventory",{}).get("available"):
            data["inventory"]=dict(available=False,reason="INVENTORY_BINDING_UNAVAILABLE");continue
        reply=act(host,pid,query)
        if reply["code"]=="REVISION_MISMATCH":raise ValueError("OBSERVATION_CONTEXT_CHANGED")
        if reply["code"]!="OK":raise ValueError("OBSERVATION_UNAVAILABLE:"+query+":"+reply["code"])
        data[query.split('.')[0]]=reply[query.split('.')[0]]
    data["snapshot"]=observe(pid)
    after=data["snapshot"]
    if not after.get("time",{}).get("paused") or any(before[k]!=after[k] for k in ("session","world","action_revision")):raise ValueError("OBSERVATION_CONTEXT_CHANGED")
    project_snapshot_capabilities(data)
    return data

def _capture_with_retries(host,pid,queries=QUERIES,*,max_context_attempts=5,max_stale_attempts=60):
    """Capture a consistent snapshot, retrying transient revision changes and post-action stale frames."""
    context_attempts=0;stale_attempts=0;total_attempts=0
    while True:
        total_attempts+=1
        try:
            data=_capture_once(host,pid) if queries is QUERIES else _capture_once(host,pid,queries)
            data["capture_attempts"]=total_attempts
            return data
        except ValueError as error:
            msg=str(error)
            if msg=="OBSERVATION_CONTEXT_CHANGED":
                context_attempts+=1
                if context_attempts>=max_context_attempts:raise
            elif msg=="SNAPSHOT_STALE":
                stale_attempts+=1
                if stale_attempts>=max_stale_attempts:raise
            else:
                raise
            time.sleep(.05)

def capture(host,pid):
    return _capture_with_retries(host,pid)


ATTENTION_QUERIES=("research.observe","focus.observe","events.observe","military.observe")

def capture_attention(host,pid,queries):
    if (not isinstance(queries,tuple) or len(set(queries))!=len(queries) or
            any(query not in ATTENTION_QUERIES for query in queries)):
        raise ValueError("INVALID_ATTENTION_QUERIES")
    data=_capture_with_retries(host,pid,queries)
    data.update(capture_scope="attention_checkpoint",captured_queries=list(queries))
    return data


def _is_country_at_war(state):
    mil=state.get("military") if isinstance(state.get("military"),dict) else {}
    if bool((mil.get("war_context") or {}).get("at_war")):return True
    targets=(((state.get("politics") or {}).get("diplomacy") or {}).get("targets") or [])
    return any(isinstance(t,dict) and t.get("at_war") is True for t in targets)


def find_unresolved_pre_wait_alerts(state):
    if not isinstance(state,dict):return []
    snap=state.get("snapshot") if isinstance(state.get("snapshot"),dict) else {}
    actions_cap=(snap.get("capabilities") or {}).get("actions") or {}
    allowed_ops=actions_cap.get("allowed") if isinstance(actions_cap.get("allowed"),list) else None
    def op_ok(op):return allowed_ops is None or op in allowed_ops
    unresolved=[]
    con=state.get("construction") if isinstance(state.get("construction"),dict) else {}
    free_civ=con.get("available_civilian_factories")
    if con.get("available") is not False and type(free_civ) is int and free_civ>0 and op_ok("construction.queue"):
        civ_t=con.get("civilian_type");mil_t=con.get("military_type")
        queued={(q.get("location"),q.get("type")) for q in (con.get("queue") or []) if isinstance(q,dict)}
        has_loc=any(
            isinstance(loc,dict) and (
                (type(civ_t) is int and loc.get("can_queue_civilian") is True and (loc.get("id"),civ_t) not in queued) or
                (type(mil_t) is int and loc.get("can_queue_military") is True and (loc.get("id"),mil_t) not in queued)
            )
            for loc in (con.get("locations") or [])
        )
        if has_loc:unresolved.append("idle_civ_factories")
    prod=state.get("production") if isinstance(state.get("production"),dict) else {}
    free_mil=prod.get("available_military_factories")
    if prod.get("available") is not False and type(free_mil) is int and free_mil>0:
        can_assign=op_ok("production.assign") and any(isinstance(ln,dict) and type(ln.get("requested_factories")) is int and ln["requested_factories"]<15 for ln in (prod.get("lines") or []))
        can_create=op_ok("production.create") and "create_capability_version" in prod and any(isinstance(c,dict) and c.get("military_line_supported") is True and c.get("already_producing") is False for c in (prod.get("equipment_choices") or []))
        if can_assign or can_create:unresolved.append("idle_mil_factories")
    mil=state.get("military") if isinstance(state.get("military"),dict) else {}
    unass=mil.get("unassigned_unit_count")
    if mil.get("available") is not False and type(unass) is int and unass>0:
        armies=mil.get("armies") if isinstance(mil.get("armies"),dict) else {}
        sup=armies.get("supported_actions") or []
        cat_ok=armies.get("capability_catalog_version")==1 and armies.get("catalog_complete") is True
        can_all=cat_ok and "military.army_create_all" in sup and op_ok("military.army_create_all")
        can_asg=cat_ok and "military.army_assign" in sup and op_ok("military.army_assign") and any(isinstance(t,dict) and t.get("can_receive_unit",t.get("eligible")) is True for t in (armies.get("targets") or []))
        can_one=op_ok("military.army_create") and any(isinstance(u,dict) and (u.get("exercise") or {}).get("available") is True and (u.get("exercise") or {}).get("can_create_army") is True for u in (mil.get("units") or []))
        if can_all or can_asg or can_one:unresolved.append("unassigned_divisions")
    return unresolved


def _supply_reserve_exempt(state):
    """Divisions explicitly pulled to reserve (or flagged by supply overload advisor) are exempt from no-order gate."""
    explicit = {
        uid for uid in (((state or {}).get("strategic_plan") or {}).get("reserve_units") or [])
        if isinstance(uid, str) and uid
    }
    try:
        from map_and_tree_intel import analyze_frontlines
        alert=(analyze_frontlines(state) or {}).get("supply_overload_alert") or {}
        explicit.update(uid for a in (alert.get("armies") or []) if isinstance(a,dict) for uid in (a.get("excess_divisions_to_reserve") or []))
    except Exception:
        pass
    return tuple(sorted(explicit))


def find_unassigned_commander_blockers(state):
    """Return unled armies / army groups that have available or recruitable commanders."""
    if not isinstance(state,dict):return {}
    mil=state.get("military") if isinstance(state.get("military"),dict) else {}
    if not mil or mil.get("available") is False:return {}
    armies_cat=mil.get("armies") if isinstance(mil.get("armies"),dict) else {}
    groups_cat=mil.get("army_groups") if isinstance(mil.get("army_groups"),dict) else {}
    cmdrs_cat=mil.get("commanders") if isinstance(mil.get("commanders"),dict) else {}
    if armies_cat.get("available") is not True or cmdrs_cat.get("available") is not True:return {}
    snap=state.get("snapshot") if isinstance(state.get("snapshot"),dict) else {}
    allowed_ops=((snap.get("capabilities") or {}).get("actions") or {}).get("allowed")
    def op_ok(op):return not isinstance(allowed_ops,list) or op in allowed_ops
    sup_ops=set(armies_cat.get("supported_actions") or ())

    assigned_lids=set()
    for a in (armies_cat.get("targets") or []):
        if isinstance(a,dict):
            lid=a.get("leader_ref") if "leader_ref" in a else a.get("leader")
            if lid and lid!="0000000000000000":assigned_lids.add(lid)
    for g in (groups_cat.get("targets") or []):
        if isinstance(g,dict):
            lid=g.get("leader_ref")
            if lid and lid!="0000000000000000":assigned_lids.add(lid)

    idle_generals=[]
    idle_fms=[]
    promotable_generals=[]
    for c in (cmdrs_cat.get("targets") or []):
        if not isinstance(c,dict):continue
        ldr=c.get("leader") if isinstance(c.get("leader"),dict) else {}
        lid=ldr.get("id")
        if not lid:continue
        rc=ldr.get("rank_code")
        asg_ref=ldr.get("assigned_army_ref")
        is_idle=(lid not in assigned_lids and asg_ref in (None,"","0000000000000000"))
        info={"index":c.get("index"),"id":lid,"name":ldr.get("name"),"rank_code":rc,"max_divisions":ldr.get("max_divisions"),"max_armies":ldr.get("max_armies"),"can_promote":ldr.get("can_promote")}
        if rc==1 and is_idle:idle_generals.append(info)
        if rc==0 and is_idle:idle_fms.append(info)
        if rc==1 and ldr.get("can_promote") is True:promotable_generals.append(info)

    can_recruit_gen=bool("military.leader_recruit" in sup_ops and op_ok("military.leader_recruit") and cmdrs_cat.get("can_recruit_general") is True)
    unled_armies=[]
    if "military.army_leader_assign" in sup_ops and "military.army_leader_options" in sup_ops and op_ok("military.army_leader_assign") and op_ok("military.army_leader_options"):
        if idle_generals or can_recruit_gen:
            for a in (armies_cat.get("targets") or []):
                if not isinstance(a,dict):continue
                lid=a.get("leader_ref") if "leader_ref" in a else a.get("leader")
                # `eligible` turns False as soon as the army owns orders; leadership must not depend on it.
                flat=(a.get("training") or {}).get("all_members_owned_flat",a.get("eligible"))
                if len(a.get("members") or [])>0 and flat is not False and lid in (None,"","0000000000000000"):
                    unled_armies.append({"index":a.get("index"),"id":a.get("id"),"members":len(a.get("members") or [])})

    unled_groups=[]
    if groups_cat.get("available") is True and "military.army_group_leader_assign" in sup_ops and op_ok("military.army_group_leader_assign"):
        can_promote=bool("military.leader_promote" in sup_ops and op_ok("military.leader_promote") and promotable_generals)
        if idle_fms or can_promote:
            for g in (groups_cat.get("targets") or []):
                if not isinstance(g,dict):continue
                acnt=g.get("army_count") if g.get("army_count") is not None else len(g.get("army_indices") or [])
                if int(acnt or 0)>0 and g.get("leader_ref") in (None,"","0000000000000000"):
                    unled_groups.append({"index":g.get("index"),"id":g.get("id"),"army_count":acnt})

    if not unled_armies and not unled_groups:
        return {}
    return {
        "unled_armies":unled_armies,
        "unled_army_groups":unled_groups,
        "idle_generals":idle_generals[:10],
        "idle_field_marshals":idle_fms[:8],
        "promotable_generals":promotable_generals[:8],
        "can_recruit_general":can_recruit_gen,
        "recruit_general_cp_cost":cmdrs_cat.get("recruit_general_cp_cost"),
        "command_power":mil.get("command_power"),
    }


def _is_country_capitulated(state):
    if not isinstance(state,dict):
        return False
    return isinstance(state.get("country_defeated"),dict) or ((((state.get("military") or {}).get("war_context") or {}).get("capitulation") or {}).get("has_capitulated") is True)


def _collect_guided_pre_wait_items(state):
    """Collect strategic pre-wait conditions that block only in guided mode (advisory in advisory mode)."""
    import campaign_guards as cg
    from plan_guard import find_unready_prewar_borders
    items=[]
    unresolved=find_unresolved_pre_wait_alerts(state)
    if unresolved:
        items.append({
            "gate_code":"UNRESOLVED_SETUP_ALERTS_BLOCK_TIME_WAIT",
            "advisory_code":"UNRESOLVED_SETUP_ALERTS",
            "gate_extra":{"unresolved":unresolved},
            "detail":unresolved,
            "fix":"Resolve idle_civ_factories (construction.queue), idle_mil_factories (production.assign/create), unassigned_divisions (military.army_create_all/army_fill).",
        })
    unled=find_unassigned_commander_blockers(state)
    if unled:
        items.append({
            "gate_code":"UNASSIGNED_COMMANDER_BLOCKS_TIME_WAIT",
            "advisory_code":"UNASSIGNED_COMMANDER",
            "gate_extra":{"armies":unled.get("unled_armies"),"groups":unled.get("unled_army_groups")},
            "detail":{"armies":unled.get("unled_armies"),"groups":unled.get("unled_army_groups")},
            "fix":"Assign free commanders via military.army_leader_options/army_leader_assign or army_group_leader_assign (or recruit via military.leader_recruit).",
        })
    terr=((state.get("strategic_plan") or {}).get("territory") or {})
    if isinstance(terr,dict) and terr.get("pending_review") is True:
        items.append({
            "gate_code":"TERRITORY_LOST_FRONTLINE_REVIEW_REQUIRED",
            "advisory_code":"TERRITORY_LOST_FRONTLINE_REVIEW",
            "gate_extra":{"lost_count":len(terr.get("lost") or [])},
            "detail":{"lost_count":len(terr.get("lost") or []),"lost":(terr.get("lost") or [])[:16]},
            "fix":"Inspect military frontlines and update military_and_frontline_plan via hoi4_plan(action='update').",
        })
    no_grp=cg.find_armies_without_group(state)
    if no_grp:
        items.append({
            "gate_code":"ARMY_GROUP_REQUIRED_BLOCKS_TIME_WAIT",
            "advisory_code":"ARMY_GROUP_REQUIRED",
            "gate_extra":{"armies":no_grp},
            "detail":no_grp,
            "fix":"Assign armies to an army group via military.army_group_create/army_group_assign.",
        })
    over=cg.find_actionable_over_cap_armies(state)
    if over:
        items.append({
            "gate_code":"ARMY_OVER_CAP_BLOCKS_TIME_WAIT",
            "advisory_code":"ARMY_OVER_CAP",
            "gate_extra":{"armies":[a.get("army",a.get("army_index")) for a in over]},
            "detail":over,
            "fix":"Rebalance excess divisions via military.army_assign or military.army_split_half.",
        })
    idle_uncov=cg.find_idle_armies_while_war_uncovered(state)
    if idle_uncov:
        items.append({
            "gate_code":"UNASSIGNED_FRONTLINE_WHILE_WAR_SECTOR_UNCOVERED",
            "advisory_code":"UNASSIGNED_FRONTLINE_WHILE_WAR_SECTOR_UNCOVERED",
            "gate_extra":{"idle_armies":idle_uncov.get("idle_armies")},
            "detail":idle_uncov,
            "fix":"Assign idle armies to uncovered enemy front sectors via military.frontline_options -> frontline_create.",
        })
    if "military.plan_assign" in (((state.get("military") or {}).get("armies") or {}).get("supported_actions") or []):
        no_ord=cg.find_divisions_missing_order(state,exempt=_supply_reserve_exempt(state))
        if no_ord:
            items.append({
                "gate_code":"DIVISIONS_WITHOUT_ORDERS_BLOCK_TIME_WAIT",
                "advisory_code":"DIVISIONS_WITHOUT_ORDERS",
                "gate_extra":{"armies":[a.get("army",a.get("army_index")) for a in no_ord]},
                "detail":no_ord,
                "fix":"Assign unordered stationary divisions to army orders via military.plan_assign(0, order_id, unit=...).",
            })
    def_due=cg.find_defense_plan_due(state) if (isinstance(state.get("strategic_plan"),dict) or _is_country_at_war(state)) else None
    if def_due:
        def_due_slim={k:v for k,v in def_due.items() if k!="candidate_states"}
        if isinstance(def_due.get("candidate_states"),list):
            def_due_slim["candidate_states_count"]=len(def_due["candidate_states"])
            def_due_slim["sample_states"]=[[s.get("id"),s.get("name")] for s in def_due["candidate_states"][:5] if isinstance(s,dict)]
        items.append({
            "gate_code":"DEFENSE_STATE_PLAN_REQUIRED",
            "advisory_code":"DEFENSE_STATE_PLAN_REQUIRED",
            "gate_extra":{"detail":def_due_slim},
            "detail":def_due_slim,
            "fix":"Inspect hoi4_inspect_domain('military','defense') and call hoi4_plan(action='update', guarded_states=[...]).",
        })
    unready=find_unready_prewar_borders(state)
    if unready:
        items.append({
            "gate_code":"PREWAR_BORDER_DEPLOYMENT_REQUIRED",
            "advisory_code":"PREWAR_BORDER_DEPLOYMENT_REQUIRED",
            "gate_extra":{"targets":[u.get("target_tag") or u.get("border_tag") for u in unready]},
            "detail":unready,
            "fix":"Draw border frontlines on planned war targets before advancing time.",
        })
    brief=((state.get("strategic_plan") or {}).get("briefing") or {})
    if isinstance(brief,dict) and brief.get("unread") is True:
        items.append({
            "gate_code":"BRIEFING_UNREAD_BLOCKS_TIME_WAIT",
            "advisory_code":"BRIEFING_UNREAD",
            "gate_extra":{},
            "detail":{"last_period":brief.get("last_period")},
            "fix":"Call hoi4_briefing(section='all') to review the strategic briefing.",
        })
    return items


def collect_blocking_pre_wait_gates(state):
    """Return ALL currently active blocking gates preventing time.wait/time.advance in priority order."""
    if not isinstance(state,dict):
        return []
    gates=[]
    if _is_country_capitulated(state):
        gates.append({"code":"COUNTRY_CAPITULATED","fix":"Call hoi4_finish_session(reason='CAPITULATED')."})
        return gates
    import campaign_guards as cg
    mode=effective_guard_mode(state)
    explicit_mode=normalize_guard_mode(state.get("guard_mode"),default=None)
    if not state.get("ignore_event_gate") and (explicit_mode is not None or state.get("enforce_setup_alerts") is True or mode=="guided"):
        evs=cg.pending_event_choices(state)
        if evs:
            gates.append({"code":"EVENT_CHOICE_REQUIRED_BEFORE_WAIT","count":len(evs),"fix":"Resolve pending events via events.choose(event_id, option_index)."})
    if mode=="guided":
        for item in _collect_guided_pre_wait_items(state):
            gates.append({"code":item["gate_code"],**item["gate_extra"],"fix":item["fix"]})
    return gates


def collect_advisory_pre_wait_notes(state):
    """Return non-blocking strategic advisory notes (never block time.wait)."""
    if not isinstance(state,dict) or _is_country_capitulated(state):
        return []
    import campaign_guards as cg
    notes=[]
    allies=cg.find_callable_allies(state)
    if allies:
        notes.append({
            "code":"CALLABLE_ALLIES_NOT_CALLED",
            "advisory":True,
            "blocking":False,
            "detail":allies[:8],
            "hint":"Callable allies available via diplomacy.call_ally(ally_id, enemy_id); keeping puppets/allies out of a war can be a valid strategic choice.",
        })
    if cg.real_enemy_ids(state):
        neut=cg.find_neutral_frontlines(state)
        if neut:
            notes.append({
                "code":"NEUTRAL_FRONTLINE",
                "advisory":True,
                "blocking":False,
                "detail":neut,
                "hint":"Frontline(s) face neutral borders rather than active enemies; keep for deterrence/guarding or reassign via military.frontline_delete/create.",
            })
    if effective_guard_mode(state)!="guided":
        for item in _collect_guided_pre_wait_items(state):
            notes.append({
                "code":item["advisory_code"],
                "advisory":True,
                "blocking":False,
                "detail":item["detail"],
                "hint":item["fix"],
            })
    return notes


def evaluate_war_declaration_readiness(state,decision):
    """Return a non-blocking advisory dict if declare_war targets a land neighbor with no frontline/fallback/area-defense prep."""
    if not isinstance(state,dict) or not isinstance(decision,dict) or decision.get("operation")!="diplomacy.declare_war":
        return None
    target_id=decision.get("parameter",0)
    options=state.get("declaration_options") if isinstance(state.get("declaration_options"),dict) else {}
    if options.get("target_country_id") not in (None,target_id):
        return None
    frontier=options.get("frontier") if isinstance(options.get("frontier"),dict) else {}
    borders=frontier.get("borders") if frontier.get("available") is True and frontier.get("complete") is True else []
    border_own={b.get("own_province") for b in (borders or []) if isinstance(b,dict) and type(b.get("own_province")) is int}
    if not border_own:
        return None
    armies_cat=(state.get("military") or {}).get("armies") or {}
    army_targets=armies_cat.get("targets") or []
    if armies_cat.get("available") is not True or not army_targets or not all((a.get("battle_plan_tree") or {}).get("available") is True for a in army_targets if isinstance(a,dict)):
        return None
    orders=[
        o for a in army_targets if isinstance(a,dict)
        for o in ((a.get("battle_plan_tree") or {}).get("orders") or [])
        if isinstance(o,dict) and not o.get("auxiliary")
    ]
    front_provs={
        p for o in orders
        if o.get("native_type")==2 and not o.get("fallback")
        for p in (o.get("provinces") or []) if type(p) is int
    }
    has_fallback=any(o.get("fallback") is True and bool(o.get("provinces")) for o in orders)
    has_area_defense=any(bool(o.get("target_states")) for o in orders)
    if (front_provs & border_own) or has_fallback or has_area_defense:
        return None
    return {
        "code":"WAR_DECLARATION_WITHOUT_FRONTLINE",
        "advisory":True,
        "blocking":False,
        "operation":"diplomacy.declare_war",
        "target_country_id":target_id,
        "detail":{
            "target_country_id":target_id,
            "border_edge_count":len(borders or []),
            "border_own_provinces":sorted(border_own)[:12],
            "has_border_frontline":False,
            "has_fallback_line":False,
            "has_area_defense":False,
        },
        "hint":(
            f"Declaring war on land neighbor country_id={target_id} ({len(borders or [])} border edges) "
            "with no border frontline, fallback line, or area-defense order on any army. "
            "If intentional (e.g. surprise attack or naval landing), proceed; otherwise prepare a frontline or fallback line first."
        ),
    }


def evaluate_offensive_target_advisory(state,decision):
    """Return a non-blocking advisory dict for pre-war offensive planning arrows or neutral plan_enable while at war."""
    if not isinstance(state,dict) or not isinstance(decision,dict):
        return None
    op=decision.get("operation")
    param=decision.get("parameter",0)
    sec=decision.get("secondary",0)
    if op in ("military.offensive_create","military.offensive_create_selected"):
        options=state.get("offensive_options") if isinstance(state.get("offensive_options"),dict) else {}
        if options.get("army_index") not in (None,param):
            return None
        picked=next((x for x in (options.get("options") or []) if isinstance(x,dict) and x.get("index")==sec),None)
        if not picked or picked.get("at_war_with_controller") is not False:
            return None
        prov=picked.get("province")
        ctrl=picked.get("controller")
        ctrl_tag=picked.get("controller_tag")
        pub=picked.get("public_context") if isinstance(picked.get("public_context"),dict) else {}
        state_name=pub.get("state_name")
        return {
            "code":"PREWAR_OFFENSIVE_PLANNING_ARROW",
            "advisory":True,
            "blocking":False,
            "operation":op,
            "detail":{
                "army_index":param,
                "option_index":sec,
                "province":prov,
                "controller":ctrl,
                "controller_tag":ctrl_tag,
                "state_name":state_name,
                "at_war_with_controller":False,
                "country_at_war":_is_country_at_war(state),
            },
            "hint":(
                f"Offensive plan arrow to province {prov} ({state_name or ctrl_tag or ctrl}) targets a non-war country. "
                "Created stopped (execution_enabled=false) to accumulate Planning Bonus ahead of war; keep execution paused until war is declared."
            ),
        }
    if op=="military.plan_enable":
        if not _is_country_at_war(state):
            return None
        armies_cat=(state.get("military") or {}).get("armies") or {}
        target=next((x for x in (armies_cat.get("targets") or []) if isinstance(x,dict) and x.get("index")==param),None)
        if not target or (target.get("battle_plan_tree") or {}).get("available") is not True:
            return None
        tree_orders=(target.get("battle_plan_tree") or {}).get("orders") or []
        by_id={o.get("id"):o for o in tree_orders if isinstance(o,dict) and o.get("id") is not None}
        stack=[sec];visited=set();off_dests=set()
        while stack:
            oid=stack.pop()
            if oid in visited:continue
            visited.add(oid)
            node=by_id.get(oid)
            if not node:continue
            if node.get("native_type")==1 and not node.get("auxiliary") and node.get("provinces"):
                off_dests.add(node["provinces"][-1])
            for cid in (node.get("children") or []):stack.append(cid)
        if not off_dests:
            return None
        prov_war={}
        for e in ((state.get("military") or {}).get("ordinary_movement_options") or []):
            if isinstance(e,dict) and e.get("target") in off_dests and isinstance(e.get("at_war_with_controller"),bool):
                prov_war[e["target"]]=prov_war.get(e["target"],False) or e["at_war_with_controller"]
        off_cache=state.get("offensive_options") if isinstance(state.get("offensive_options"),dict) else {}
        for o in (off_cache.get("options") or []):
            if isinstance(o,dict) and o.get("province") in off_dests and isinstance(o.get("at_war_with_controller"),bool):
                prov_war[o["province"]]=prov_war.get(o["province"],False) or o["at_war_with_controller"]
        if prov_war and not any(prov_war.values()):
            return {
                "code":"OFFENSIVE_TARGET_NOT_AT_WAR",
                "advisory":True,
                "blocking":False,
                "operation":op,
                "detail":{
                    "army_index":param,
                    "root_order_id":sec,
                    "offensive_destinations":sorted(off_dests),
                    "province_at_war":prov_war,
                },
                "hint":(
                    f"Enabling offensive plan {sec} on army {param} toward neutral/non-war province(s) {sorted(prov_war)} while at war. "
                    "Keep execution paused (military.plan_disable) if only building Planning Bonus before declaring war."
                ),
            }
    return None


def validate_decision(state,decision):
    if not isinstance(decision,dict):raise ValueError("DECISION_OBJECT_REQUIRED")
    if set(decision)-{"operation","parameter","secondary","world","action_revision","reason","unit","attention","selected_units","provinces","states","designer_spec","intel_op_spec","invasion_spec","send_ll_spec"}:raise ValueError("UNKNOWN_DECISION_FIELD")
    if "selected_units"in decision and decision.get("operation") not in ("military.offensive_create_selected","diplomacy.send_volunteers"):raise ValueError("SELECTED_UNITS_ONLY_FOR_SELECTED_OFFENSIVE")
    if "provinces"in decision and decision.get("operation") not in ("military.fallback_create","construction.build_railway"):raise ValueError("PROVINCES_ONLY_FOR_FALLBACK_CREATE")
    if "states"in decision and decision.get("operation")!="military.area_defense_create":raise ValueError("STATES_ONLY_FOR_AREA_DEFENSE_CREATE")
    if "designer_spec"in decision and decision.get("operation")!="equipment.create_variant":raise ValueError("DESIGNER_SPEC_ONLY_FOR_CREATE_VARIANT")
    if "intel_op_spec"in decision and decision.get("operation")!="intelligence.start_operation":raise ValueError("INTEL_OP_SPEC_ONLY_FOR_START_OPERATION")
    if "invasion_spec"in decision and decision.get("operation") not in ("military.naval_invasion_create","military.paradrop_create"):raise ValueError("INVASION_SPEC_ONLY_FOR_INVASION_OR_PARADROP")
    if "send_ll_spec"in decision and decision.get("operation")!="diplomacy.send_lend_lease":raise ValueError("SEND_LL_SPEC_ONLY_FOR_SEND_LEND_LEASE")
    operation=decision.get("operation")
    if operation not in ALLOWED:raise ValueError("UNSUPPORTED_TYPED_DECISION")
    snapshot=state["snapshot"]
    if decision.get("world")!=snapshot["world"]["incarnation"] or decision.get("action_revision")!=snapshot["action_revision"]:raise ValueError("DECISION_CONTEXT_MISMATCH")
    parameter=decision.get("parameter",0);secondary=decision.get("secondary",0)
    if type(parameter) is not int or type(secondary) is not int:raise ValueError("INTEGER_PARAMETERS_REQUIRED")
    actions_cap=(snapshot.get("capabilities") or {}).get("actions")
    if isinstance(actions_cap,dict) and actions_cap.get("available") is False:
        cap_allowed=actions_cap.get("allowed")
        if isinstance(cap_allowed,list) and operation not in cap_allowed:
            raise ValueError("ACTION_BLOCKED_BY_CAPABILITY_GATE")
    if operation in ("diplomacy.justify_state","diplomacy.declare_war","focus.select"):
        from plan_guard import check_plan_deviation
        check_plan_deviation(state,decision)
    if operation=="research.start":
        research=state.get("research",{});slots=research.get("slots");candidates=research.get("candidates")
        if "unit" in decision or not 0<=parameter<16 or not 1<=secondary<=4096:raise ValueError("RESEARCH_START_INVALID")
        if isinstance(slots,list) and slots:
            if (any(not isinstance(x,dict) or type(x.get("slot")) is not int or not 0<=x["slot"]<16 or type(x.get("technology_id")) is not int or x["technology_id"]<0 for x in slots) or
                len({x["slot"] for x in slots})!=len(slots)):raise ValueError("RESEARCH_START_SLOT_OR_TECH_INELIGIBLE")
            selected=[x for x in slots if x["slot"]==parameter]
            if len(selected)!=1 or selected[0]["technology_id"]!=0 or any(x["technology_id"]==secondary for x in slots):raise ValueError("RESEARCH_START_SLOT_OR_TECH_INELIGIBLE")
        if isinstance(candidates,list):
            _,blocked_ids,_=active_research_blocked_ids(research)
            choices=[x for x in candidates if isinstance(x,dict) and x.get("id")==secondary]
            if research.get("catalog_complete") is True:
                if len(choices)!=1 or not is_research_candidate_eligible(choices[0],blocked_ids,require_native_flag=True):raise ValueError("RESEARCH_START_CANDIDATE_NOT_ELIGIBLE")
            elif choices and not is_research_candidate_eligible(choices[0],blocked_ids,require_native_flag=False):raise ValueError("RESEARCH_START_CANDIDATE_NOT_ELIGIBLE")
    if operation=="research.replace":
        research=state.get("research",{});slots=research.get("slots");candidates=research.get("candidates")
        if ("unit" in decision or "parameter" not in decision or "secondary" not in decision or snapshot.get("mode")!="singleplayer" or snapshot.get("time",{}).get("paused") is not True or
            snapshot.get("capabilities",{}).get("research",{}).get("start_available") is not True or research.get("replacement_available") is not True or
            not isinstance(slots,list) or not isinstance(candidates,list) or not 0<=parameter<16 or not 1<=secondary<=4096):raise ValueError("RESEARCH_REPLACE_UNAVAILABLE_OR_INVALID")
        if (any(not isinstance(x,dict) or type(x.get("slot")) is not int or not 0<=x["slot"]<16 or type(x.get("technology_id")) is not int or x["technology_id"]<0 for x in slots) or
            len({x["slot"] for x in slots})!=len(slots)):raise ValueError("RESEARCH_REPLACE_SLOT_INVALID")
        selected=[x for x in slots if x["slot"]==parameter];choices=[x for x in candidates if isinstance(x,dict) and type(x.get("id")) is int and x["id"]==secondary]
        _,blocked_ids,_=active_research_blocked_ids(research)
        if (len(selected)!=1 or selected[0]["technology_id"]<=0 or any(x["technology_id"]==secondary for x in slots) or
            len(choices)!=1 or not is_research_candidate_eligible(choices[0],blocked_ids,require_native_flag=True)):raise ValueError("RESEARCH_REPLACE_CURRENT_SELECTION_REQUIRED")
    if operation=="production.create" and "create_capability_version" in state.get("production",{}):
        if "unit" in decision or "parameter" not in decision:raise ValueError("PRODUCTION_CREATE_EXPLICIT_CHOICE_REQUIRED")
        validate_production_create(state,parameter,secondary)
    if operation=="production.assign":
        prod=state.get("production",{});lines=prod.get("lines")
        if "unit" in decision or not 0<=parameter<2048 or not 0<=secondary<=15:raise ValueError("PRODUCTION_ASSIGN_PARAMETERS_INVALID")
        if isinstance(lines,list):
            row=next((x for x in lines if isinstance(x,dict) and x.get("line")==parameter),None)
            if not row:raise ValueError("PRODUCTION_ASSIGN_LINE_NOT_FOUND")
            prev=row.get("requested_factories");avail=prod.get("available_military_factories")
            if type(prev) is int and type(avail) is int and secondary>prev and secondary-prev>avail:raise ValueError("PRODUCTION_ASSIGN_INSUFFICIENT_FACTORIES")
    if operation=="construction.queue":
        con=state.get("construction",{});locs=con.get("locations")
        if "unit" in decision:raise ValueError("CONSTRUCTION_QUEUE_INVALID_REQUEST")
        if isinstance(locs,list):
            civ_type=con.get("civilian_type");mil_type=con.get("military_type")
            btypes=con.get("building_types") if isinstance(con.get("building_types"),dict) else {}
            valid_tokens=set(v for v in btypes.values() if type(v) is int)
            if type(civ_type) is int:valid_tokens.add(civ_type)
            if type(mil_type) is int:valid_tokens.add(mil_type)
            if valid_tokens and secondary not in valid_tokens:raise ValueError("CONSTRUCTION_QUEUE_INVALID_TYPE")
            row=next((x for x in locs if isinstance(x,dict) and x.get("id")==parameter),None)
            queued=any(isinstance(q,dict) and q.get("location")==parameter and q.get("type")==secondary for q in (con.get("queue") or []))
            if not row or queued:raise ValueError("CONSTRUCTION_QUEUE_LOCATION_NOT_ELIGIBLE")
            can_types=row.get("can_queue_types")
            if isinstance(can_types,list):
                if secondary not in can_types:raise ValueError("CONSTRUCTION_QUEUE_LOCATION_NOT_ELIGIBLE")
            elif (type(civ_type) is int and secondary==civ_type and row.get("can_queue_civilian") is not True) or (type(mil_type) is int and secondary==mil_type and row.get("can_queue_military") is not True):
                raise ValueError("CONSTRUCTION_QUEUE_LOCATION_NOT_ELIGIBLE")
    if operation=="construction.cancel":
        con=state.get("construction",{});queue=con.get("queue") if isinstance(con.get("queue"),list) else []
        if "unit" in decision or not 0<=parameter<2048 or not 0<=secondary<=100 or con.get("cancel_available") is not True or not any(isinstance(q,dict) and q.get("index")==parameter for q in queue):
            raise ValueError("CONSTRUCTION_CANCEL_NOT_ELIGIBLE")
    if "attention" in decision and operation!="time.wait":raise ValueError("ATTENTION_ONLY_FOR_TIME_WAIT")
    if operation in ('peace.select_take_state','peace.select_puppet','peace.select_action','peace.submit','peace.done','peace.pass'):
        peace=state.get('politics',{}).get('peace',{});context=peace.get('context',{})
        if ('unit' in decision or peace.get('available') is not True or peace.get('pending') is not True or peace.get('complete') is not True or
            peace.get('capability_catalog_version')!=1 or operation not in peace.get('supported_actions',[]) or peace.get('can_act') is not True or
            any(context.get(k)!=snapshot.get(k) for k in ('session','world','action_revision'))):raise ValueError('PEACE_CURRENT_QUOTE_REQUIRED')
        if operation in ('peace.select_take_state','peace.select_puppet'):
            opt_kind='puppet' if operation=='peace.select_puppet' else 'take_state'
            rows=[x for x in peace.get('options',[]) if x.get('type')==opt_kind and x.get('target_country')==parameter and x.get('state_id')==secondary]
            if (not 1<=parameter<=32767 or not 1<=secondary<=100000 or len(rows)!=1 or rows[0].get('selectable') is not True or rows[0].get('already_selected') is not False or
                type(rows[0].get('price')) is not int or type(peace.get('score_available')) is not int or not 0<=rows[0]['price']<=peace['score_available']):raise ValueError('PEACE_OPTION_NOT_CURRENT_OR_ELIGIBLE')
        elif operation=='peace.select_action':
            if parameter<=0 or not 0<=secondary<=4:raise ValueError('PEACE_OPTION_NOT_CURRENT_OR_ELIGIBLE')
            if parameter&0x10000:
                st_idx=parameter&0xffff
                srow=next((s for s in (peace.get('staged_actions') or []) if isinstance(s,dict) and s.get('staged_index')==st_idx),None)
                if not srow or srow.get('can_stackables') is not True:raise ValueError('PEACE_OPTION_NOT_CURRENT_OR_ELIGIBLE')
            else:
                orow=next((x for x in (peace.get('options') or []) if isinstance(x,dict) and x.get('option_index')==parameter),None)
                if not orow or orow.get('selectable') is not True or orow.get('already_selected') is not False:raise ValueError('PEACE_OPTION_NOT_CURRENT_OR_ELIGIBLE')
                if secondary>0 and orow.get('can_stackables') is not True:raise ValueError('PEACE_OPTION_NOT_CURRENT_OR_ELIGIBLE')
        elif operation=='peace.pass':
            if parameter or secondary:raise ValueError('PEACE_STEP_NOT_AVAILABLE')
        elif parameter or secondary or peace.get('can_submit' if operation=='peace.submit' else 'can_done') is not True:raise ValueError('PEACE_STEP_NOT_AVAILABLE')
    if operation=='supply.set_motorization':
        catalog=state.get('military',{}).get('supply_nodes',{});row=next((x for x in catalog.get('nodes',[])if x.get('province')==parameter),None)
        if ('unit'in decision or catalog.get('available')is not True or catalog.get('complete')is not True or catalog.get('capability_catalog_version')!=1 or operation not in catalog.get('supported_actions',[]) or secondary not in (0,1,2) or not row or row.get('can_set_motorization')is not True or row.get('motorization_level')==secondary):raise ValueError('SUPPLY_MOTOR_CURRENT_OWN_NODE_REQUIRED')
    if operation=='military.order_options':
        catalog=state.get('military',{}).get('ordinary_orders',{});unit=decision.get('unit')
        if (parameter or secondary or not isinstance(unit,str) or not re.fullmatch('[0-9a-f]{16}',unit) or not int(unit,16) or
            catalog.get('available')is not True or catalog.get('capability_catalog_version')!=1 or operation not in catalog.get('supported_actions',[]) or
            not any(u.get('id')==unit for u in state.get('military',{}).get('units',[]))):raise ValueError('ORDER_OPTIONS_CURRENT_OWN_UNIT_REQUIRED')
    if operation in ('military.move','military.attack') and 'ordinary_order_options'in state:
        unit=decision.get('unit');own=next((u for u in state.get('military',{}).get('units',[])if u.get('id')==unit),None)
        if parameter or not own:raise ValueError('ORDER_OPTIONS_CURRENT_OWN_UNIT_REQUIRED')
        rows=validate_order_quote(state['ordinary_order_options'],snapshot,unit,own.get('province'))
        if not any(row['target']==secondary and row['legal_attack'if operation=='military.attack'else'legal_move'] for row in rows):raise ValueError('ORDER_TARGET_NOT_NATIVE_ELIGIBLE')
    if operation in ("time.advance","time.wait"):
        gates=collect_blocking_pre_wait_gates(state)
        if gates:
            raise ValueError(gates[0]["code"])
    if operation=="time.wait":
        if secondary:raise ValueError("WAIT_NO_SECONDARY_PARAMETER")
        encode_wait_config(decision.get("attention"),1,1)
        catalog=state.get('research',{}).get('time_wait',{})
        if catalog.get('capability_catalog_version')!=1 or 'time.wait' not in catalog.get('supported_actions',[]):raise ValueError('NATIVE_WAIT_UNAVAILABLE')
        if parameter>catalog.get('max_hours',24):raise ValueError('WAIT_INTERVAL_UNSUPPORTED_BY_NATIVE_BUILD')
        units=(decision.get('attention') or {}).get('units',[])
        own={x.get('id')for x in state.get('military',{}).get('units',[])}
        if any(x['unit'] not in own for x in units):raise ValueError('WAIT_UNIT_NOT_CURRENT_OWN_CATALOG')
    if operation=="military.redeploy" and 'unit' in decision:
        unit=decision.get('unit');units=state.get('military',{}).get('units',[]);own=next((u for u in units if u.get('id')==unit),None)
        if parameter or not own or own.get('destination')!=0 or not 1<=secondary<=100000 or own.get('province')==secondary:raise ValueError('REDEPLOY_CURRENT_IDLE_OWN_UNIT_REQUIRED')
        if int(((own.get('combat') or {}).get('memberships') or 0))>0:raise ValueError('REDEPLOY_UNIT_IN_COMBAT')
        battle_provs={b.get('province') for b in ((state.get('military',{}).get('combat_context') or {}).get('battles') or []) if isinstance(b,dict) and isinstance(b.get('province'),int)}
        battle_provs.update(u.get('province') for u in units if isinstance(u,dict) and isinstance(u.get('province'),int) and int(((u.get('combat') or {}).get('memberships') or 0))>0)
        if secondary in battle_provs:raise ValueError('REDEPLOY_TARGET_IN_COMBAT')
        country=snapshot.get('state',{}).get('player_country',{}).get('id');origin=own.get('province')
        known=any(u.get('province')==secondary for u in units)
        adjacent=any(x.get('from')==origin and x.get('target')==secondary and x.get('edge_kind')==0 and x.get('owner')==country and x.get('controller')==country for x in state.get('military',{}).get('movement_options',[]))
        rt_map=state.get('map') if isinstance(state.get('map'),dict) else {}
        map_provs={p.get('id'):p for p in (rt_map.get('provinces') or []) if isinstance(p,dict) and isinstance(p.get('id'),int)}
        map_row=map_provs.get(secondary)
        map_controlled=bool(rt_map.get('available') is True and country and isinstance(map_row,dict) and map_row.get('c')==country)
        quote=state.get('declaration_options',{});context=quote.get('context',{});frontier=quote.get('frontier',{})
        quoted=(quote.get('available') is True and frontier.get('available') is True and frontier.get('complete') is True and frontier.get('enemy_units_read') is False and
                frontier.get('target_country_id')==quote.get('target_country_id') and all(context.get(k)==snapshot.get(k) for k in ('session','world','action_revision')) and
                any(x.get('own_province')==secondary for x in frontier.get('borders',[])) and
                any(x.get('unit')==unit and x.get('from')==origin and x.get('to')==secondary and x.get('legal_redeploy') is True for x in frontier.get('redeploy_options',[])))
        if not (known or adjacent or quoted or map_controlled):raise ValueError('REDEPLOY_OBSERVED_TARGET_OR_CURRENT_FRONTIER_QUOTE_REQUIRED')
    if operation in ("diplomacy.declaration_options","diplomacy.declare_war"):
        catalog=state.get('politics',{}).get('diplomacy',{})
        if ('unit'in decision or not 1<=parameter<=32767 or operation not in catalog.get('supported_actions',[]) or catalog.get('declaration',{}).get('available')is not True or not any(x.get('country_id')==parameter for x in catalog.get('targets',[]))):raise ValueError('DECLARATION_CURRENT_PUBLIC_TARGET_REQUIRED')
        if operation=="diplomacy.declaration_options" and secondary:raise ValueError('DECLARATION_OPTIONS_NO_GOAL_PARAMETER')
        if operation=="diplomacy.declare_war":
            options=state.get('declaration_options',{});context=options.get('context',{})
            if (not 1<=secondary<=1024 or options.get('available')is not True or options.get('complete')is not True or options.get('target_country_id')!=parameter or options.get('at_war')is not False or
                    any(context.get(k)!=snapshot.get(k)for k in ('session','world','action_revision')) or not any(x.get('index')==secondary and x.get('can_declare')is True for x in options.get('options',[]))):raise ValueError('DECLARATION_QUOTE_REQUIRED_OR_STALE_OR_INELIGIBLE')
            if effective_guard_mode(state)=="guided":
                adv=evaluate_war_declaration_readiness(state,decision)
                if adv:
                    raise ValueError(adv["code"])
    if operation in ("diplomacy.justification_options","diplomacy.justify_state","diplomacy.cancel_justification"):
        catalog=state.get("politics",{}).get("diplomacy",{})
        if (catalog.get("available")is not True or catalog.get("catalog_complete")is not True or catalog.get("capability_catalog_version")!=1 or
                operation not in catalog.get("supported_actions",[]) or not any(row.get("country_id")==parameter for row in catalog.get("targets",[]))):raise ValueError("WAR_TARGET_NOT_CURRENT_PUBLIC_CATALOG")
        if operation=="diplomacy.cancel_justification":
            observation=catalog.get('war_justification',{}).get('progress_observation',{});rows=[x for x in observation.get('active',[])if x.get('target_country_id')==parameter]
            if (secondary or 'unit' in decision or observation.get('available')is not True or observation.get('catalog_version')!=1 or len(rows)!=1 or rows[0].get('goal_type')!='take_state' or len(rows[0].get('states',[]))!=1 or rows[0].get('completion_threshold_reached')is not False):raise ValueError('CANCEL_CURRENT_OWN_PREPARATION_REQUIRED')
        if operation=="diplomacy.justification_options" and secondary:raise ValueError("WAR_OPTIONS_NO_STATE_PARAMETER")
        if operation=="diplomacy.justify_state":
            options=state.get("war_justification_options",{});context=options.get("context",{})
            if (options.get("available")is not True or options.get("complete")is not True or options.get("target_country_id")!=parameter or options.get("goal_type")!="take_state" or
                    any(context.get(k)!=snapshot.get(k)for k in ("session","world","action_revision")) or not any(row.get("state_id")==secondary and row.get("can_start")is True for row in options.get("options",[]))):raise ValueError("WAR_JUSTIFICATION_OPTIONS_REQUIRED_OR_STALE_OR_INELIGIBLE")
    if operation in ("decisions.describe","decisions.select"):
        catalog=state.get("politics",{}).get("decisions",{});row=next((r for r in catalog.get("decisions",[])if r.get("id")==parameter),None)
        if (secondary or not row or catalog.get("available")is not True or catalog.get("catalog_complete")is not True or
                catalog.get("capability_catalog_version")!=1 or operation not in catalog.get("supported_actions",[])):raise ValueError("DECISION_NOT_CURRENT_VISIBLE_CATALOG")
        if operation=="decisions.select":
            detail=state.get("decision_details",{});context=detail.get("context",{})
            if (not row.get("normal_select_supported") or not row.get("can_select") or detail.get("available")is not True or detail.get("decision_id")!=parameter or detail.get("key")!=row.get("key") or
                    any(context.get(k)!=snapshot.get(k)for k in ("session","world","action_revision"))):raise ValueError("DECISION_DESCRIPTION_REQUIRED_OR_STALE_OR_INELIGIBLE")
    if operation in ("navy.fleet_region_options","navy.add_fleet_region","navy.set_mission","navy.return_home","navy.set_engagement","navy.set_repair_mode","navy.refit_ship"):
        navy=state.get("military",{}).get("navy",{});fleet=next((f for f in navy.get("fleets",[])if f.get("id")==decision.get("unit")),None)
        if parameter or navy.get("available")is not True or navy.get("capability_catalog_version")!=1 or operation not in navy.get("supported_actions",[]):raise ValueError("NAVY_METHOD_UNAVAILABLE")
        if operation in ("navy.set_mission","navy.return_home","navy.set_engagement","navy.set_repair_mode","navy.refit_ship"):
            row=next((t for f in navy.get("fleets",[])for t in f.get("task_forces",[])if t.get("id")==decision.get("unit")),None)
            if not row:raise ValueError("NAVY_TASK_FORCE_NOT_ELIGIBLE")
            if operation=="navy.return_home":
                if secondary or not row.get("can_return_home"):raise ValueError("NAVY_HOME_RETURN_NOT_ELIGIBLE")
            elif operation=="navy.set_mission":
                if row.get("all_missions_supported") is True:
                    if not 0<=secondary<=9 or (secondary in (0,1) and not row.get("can_request_patrol" if secondary else "can_request_hold")):raise ValueError("NAVY_TASK_FORCE_NOT_ELIGIBLE")
                elif secondary not in (0,1) or not row.get("can_request_patrol" if secondary else "can_request_hold"):raise ValueError("NAVY_TASK_FORCE_NOT_ELIGIBLE")
            elif operation=="navy.set_engagement":
                if not 0<=secondary<=4:raise ValueError("NAVY_TASK_FORCE_NOT_ELIGIBLE")
            elif operation=="navy.set_repair_mode":
                if secondary<0 or (secondary&~0xffff)!=0 or (secondary&0xff)>3 or ((secondary>>8)&0xff)>1:raise ValueError("NAVY_TASK_FORCE_NOT_ELIGIBLE")
            elif operation=="navy.refit_ship":
                if not 0<=secondary<=0xffffffff or (secondary&0xffff)>=4096 or ((secondary>>16)&0xffff)>=len(row.get("ships") or []):raise ValueError("NAVY_TASK_FORCE_NOT_ELIGIBLE")
        else:
            if not fleet:raise ValueError("NAVY_FLEET_REQUIRED")
            if operation=="navy.fleet_region_options" and secondary:raise ValueError("NAVY_OPTIONS_NO_SECONDARY")
            if operation=="navy.add_fleet_region":
                options=state.get("navy_region_options",{});context=options.get("context",{})
                if options.get("fleet_id")!=decision.get("unit") or options.get("complete")is not True or any(context.get(k)!=snapshot.get(k)for k in ("session","world","action_revision")) or not any(r.get("id")==secondary and r.get("can_add")is True for r in options.get("regions",[])):raise ValueError("NAVY_REGION_OPTIONS_REQUIRED_OR_STALE")
    if operation in ("air.deploy_wing","air.rebase_wing","air.disband_wing"):
        air=state.get("military",{}).get("air",{})
        if air.get("available") is not True or operation not in (air.get("supported_actions") or []):raise ValueError("AIR_METHOD_OR_WING_UNAVAILABLE")
        if operation=="air.deploy_wing":
            if "unit" in decision or not 1<=parameter<=32768 or not 0<=secondary<=0xffffffff or (secondary&0xffff)>=4096:raise ValueError("AIR_LIFECYCLE_NOT_ELIGIBLE")
        else:
            wing=next((w for w in (air.get("wings") or []) if w.get("id")==decision.get("unit")),None)
            if parameter or not wing or (not 0<=secondary<=32768 if operation=="air.rebase_wing" else secondary!=0):raise ValueError("AIR_LIFECYCLE_NOT_ELIGIBLE")
    if operation in ("air.assign_region","air.mission_enable","air.mission_disable","air.region_options"):
        air=state.get("military",{}).get("air",{});wing=next((w for w in air.get("wings",[])if w.get("id")==decision.get("unit")),None)
        if parameter or not wing or air.get("available")is not True or air.get("capability_catalog_version")!=1 or operation not in air.get("supported_actions",[]):raise ValueError("AIR_METHOD_OR_WING_UNAVAILABLE")
        if operation=="air.region_options" and secondary:raise ValueError("AIR_OPTIONS_NO_SECONDARY")
        if operation=="air.assign_region":
            options=state.get("air_region_options",{});context=options.get("context",{})
            if (options.get("wing_id")!=decision.get("unit") or options.get("complete")is not True or
                    any(context.get(k)!=snapshot.get(k)for k in ("session","world","action_revision")) or
                    (not options.get("can_unassign") if secondary==0 else not any(r.get("id")==secondary and r.get("can_assign")is True for r in options.get("regions",[])))):raise ValueError("AIR_REGION_OPTIONS_REQUIRED_OR_STALE")
        if operation in ("air.mission_enable","air.mission_disable"):
            if wing.get("all_missions_supported") is True:
                if secondary<=0 or (secondary&(secondary-1))!=0 or (secondary&~0x3f7ff)!=0:
                    raise ValueError("AIR_MISSION_NOT_ELIGIBLE")
                if secondary in (1,4):
                    mission=wing.get("air_superiority" if secondary==1 else "interception",{})
                    if not mission.get("can_enable" if operation=="air.mission_enable" else "can_disable"):
                        raise ValueError("AIR_MISSION_NOT_ELIGIBLE")
                else:
                    w_mask=int(wing.get("mission_mask") or 0)
                    w_caps=int(wing.get("supported_mission_mask") or 0)
                    w_reg=int(wing.get("assigned_region") or 0)
                    want_en=(operation=="air.mission_enable")
                    if not w_reg or (w_mask&0x800) or (want_en and not (w_caps&secondary)) or (bool(w_mask&secondary)==want_en):
                        raise ValueError("AIR_MISSION_NOT_ELIGIBLE")
            else:
                mission=wing.get("air_superiority" if secondary==1 else "interception",{})
                if secondary not in (1,4) or not mission.get("can_enable" if operation=="air.mission_enable" else "can_disable"):raise ValueError("AIR_MISSION_NOT_ELIGIBLE")
    if operation=="air.training":
        air=state.get("military",{}).get("air",{});wing=next((w for w in air.get("wings",[])if w.get("id")==decision.get("unit")),None)
        if (parameter or secondary not in (0,1) or air.get("available")is not True or air.get("capability_catalog_version")!=1 or
                operation not in air.get("supported_actions",[]) or not wing or not wing.get("can_start_training" if secondary else "can_stop_training")):
            raise ValueError("AIR_TRAINING_WING_NOT_ELIGIBLE")
    if operation=="diplomacy.request_military_access":
        diplomacy=state.get("politics",{}).get("diplomacy",{})
        ma_dom=diplomacy.get("military_access")
        if ("unit" in decision or secondary or not 1<=parameter<=32767 or diplomacy.get("capability_catalog_version")!=1 or
                operation not in diplomacy.get("supported_actions",[]) or
                not diplomacy.get("available") or not diplomacy.get("catalog_complete")):
            raise ValueError("MILITARY_ACCESS_TARGET_NOT_ELIGIBLE")
        if isinstance(ma_dom,dict) and isinstance(ma_dom.get("targets"),list):
            if not any(row.get("country_id")==parameter and row.get("available")is True and row.get("can_request")is True for row in ma_dom["targets"]):
                raise ValueError("MILITARY_ACCESS_TARGET_NOT_ELIGIBLE")
        else:
            row=next((r for r in (diplomacy.get("targets") or []) if isinstance(r,dict) and r.get("country_id")==parameter),None)
            if not row or row.get("has_military_access") is True or row.get("at_war") is True:
                raise ValueError("MILITARY_ACCESS_TARGET_NOT_ELIGIBLE")
    if operation=="diplomacy.call_ally":
        diplomacy=state.get("politics",{}).get("diplomacy",{})
        callable_rows=diplomacy.get("callable_allies")
        if (not 1<=parameter<=32767 or not 1<=secondary<=32767 or parameter==secondary or
                diplomacy.get("available") is not True or operation not in (diplomacy.get("supported_actions") or []) or
                (isinstance(callable_rows,list) and not any(
                    isinstance(r,dict) and r.get("ally_country_id")==parameter and r.get("enemy_country_id")==secondary
                    for r in callable_rows
                ))):
            raise ValueError("DIPLOMACY_CALL_ALLY_NOT_ELIGIBLE")
    if operation in ("diplomacy.improve_relations","diplomacy.stop_improving"):
        diplomacy=state.get("politics",{}).get("diplomacy",{})
        if "unit" in decision or secondary or not 1<=parameter<=32767 or not diplomacy.get("available") or not diplomacy.get("catalog_complete"):
            raise ValueError("DIPLOMACY_TARGET_NOT_ELIGIBLE")
        row=next((r for r in (diplomacy.get("targets") or []) if isinstance(r,dict) and r.get("country_id")==parameter),None)
        if not row:
            raise ValueError("DIPLOMACY_TARGET_NOT_ELIGIBLE")
        cap_field="can_stop_improving" if operation=="diplomacy.stop_improving" else "can_start_improving"
        if cap_field in row:
            if row.get(cap_field) is not True:
                raise ValueError("DIPLOMACY_TARGET_NOT_ELIGIBLE")
        else:
            if operation not in (diplomacy.get("supported_actions") or []):
                raise ValueError("DIPLOMACY_TARGET_NOT_ELIGIBLE")
            if isinstance(row.get("outgoing_improve_active"),bool):
                if (operation=="diplomacy.stop_improving" and not row["outgoing_improve_active"]) or (operation=="diplomacy.improve_relations" and row["outgoing_improve_active"]):
                    raise ValueError("DIPLOMACY_TARGET_NOT_ELIGIBLE")
            if operation=="diplomacy.improve_relations" and row.get("at_war") is True:
                raise ValueError("DIPLOMACY_TARGET_NOT_ELIGIBLE")
    if operation=="diplomacy.send_attache":
        diplomacy=state.get("politics",{}).get("diplomacy",{})
        targets=diplomacy.get("targets") or []
        if ("unit" in decision or not 1<=parameter<=32767 or secondary not in (0,1) or
                diplomacy.get("available") is not True or operation not in (diplomacy.get("supported_actions") or []) or
                not any(isinstance(r,dict) and r.get("country_id")==parameter for r in targets)):
            raise ValueError("DIPLOMACY_ATTACHE_NOT_ELIGIBLE")
    if operation=="diplomacy.request_market_access":
        diplomacy=state.get("politics",{}).get("diplomacy",{})
        targets=diplomacy.get("targets") or []
        if ("unit" in decision or not 1<=parameter<=32767 or secondary not in (0,1) or
                diplomacy.get("available") is not True or operation not in (diplomacy.get("supported_actions") or []) or
                not any(isinstance(r,dict) and r.get("country_id")==parameter for r in targets)):
            raise ValueError("MARKET_ACCESS_TARGET_NOT_ELIGIBLE")
    if operation=="diplomacy.request_lend_lease":
        diplomacy=state.get("politics",{}).get("diplomacy",{})
        targets=diplomacy.get("targets") or []
        if ("unit" in decision or not 1<=parameter<=32767 or not 0<=secondary<=1024 or
                diplomacy.get("available") is not True or operation not in (diplomacy.get("supported_actions") or []) or
                not any(isinstance(r,dict) and r.get("country_id")==parameter for r in targets)):
            raise ValueError("LEND_LEASE_REQUEST_NOT_ELIGIBLE")
        mkt=state.get("market")
        if secondary>0 and isinstance(mkt,dict) and isinstance(mkt.get("lend_lease_archetypes"),list):
            if not any(isinstance(a,dict) and a.get("index")==secondary for a in mkt["lend_lease_archetypes"]):
                raise ValueError("LEND_LEASE_REQUEST_NOT_ELIGIBLE")
    if operation=="equipment.designer_observe":
        prd_dom=state.get("production") or {}
        if "unit" in decision or parameter!=0 or secondary!=0 or prd_dom.get("designer_supported") is not True:
            raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
    if operation=="equipment.create_variant":
        from act import encode_designer_spec
        prd_dom=state.get("production") or {}
        if "unit" in decision or parameter not in (0,1) or secondary!=0 or prd_dom.get("designer_supported") is not True:
            raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
        spec=decision.get("designer_spec")
        encode_designer_spec(spec)
        des=state.get("designer")
        if isinstance(des,dict) and des.get("available") is True:
            t_key=spec.get("type") or spec.get("type_key")
            b_var=spec.get("base_variant")
            t_obj=None
            if b_var:
                v_obj=next((v for v in (des.get("existing_variants") or []) if isinstance(v,dict) and str(v.get("id","")).lower()==str(b_var).lower()),None)
                if v_obj is None:
                    raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
                if not t_key:
                    t_key=v_obj.get("type_key")
            if t_key:
                t_obj=next((t for t in (des.get("designable_types") or []) if isinstance(t,dict) and t.get("type_key")==t_key),None)
                if t_obj is None:
                    raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
            if isinstance(t_obj,dict):
                unlocked_keys={m.get("key") for m in (des.get("unlocked_modules") or []) if isinstance(m,dict) and m.get("key")}
                slots_map={s.get("slot"):s for s in (t_obj.get("slots") or []) if isinstance(s,dict) and s.get("slot")}
                for sk,mk in (spec.get("modules") or {}).items():
                    if sk not in slots_map:
                        raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
                    if mk in (None,"","empty","none"):
                        continue
                    if mk not in unlocked_keys:
                        raise ValueError("DESIGNER_MODULE_NOT_UNLOCKED")
                    allowed_mods=slots_map[sk].get("allowed_unlocked_modules")
                    if isinstance(allowed_mods,list) and mk not in allowed_mods:
                        raise ValueError("DESIGNER_MODULE_NOT_ALLOWED_IN_SLOT")
                upg_map={u.get("key"):u for u in (t_obj.get("upgrades") or []) if isinstance(u,dict) and u.get("key")}
                for uk,lv in (spec.get("upgrades") or {}).items():
                    if uk not in upg_map:
                        raise ValueError("DESIGNER_UNAVAILABLE_OR_INVALID_SPEC")
                    if int(lv)>int(upg_map[uk].get("max_level") or 0):
                        raise ValueError("DESIGNER_UPGRADE_EXCEEDS_MAX")
    if operation=="occupation.observe":
        pol_dom=state.get("politics") or {}
        if "unit" in decision or parameter!=0 or secondary!=0 or pol_dom.get("occupation_supported") is not True:
            raise ValueError("OCCUPATION_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="occupation.set_law":
        pol_dom=state.get("politics") or {}
        if "unit" in decision or not 0<=parameter<=32767 or (not 0<=secondary<=63 and secondary!=0xffff) or (parameter==0 and secondary==0xffff) or pol_dom.get("occupation_supported") is not True:
            raise ValueError("OCCUPATION_SET_LAW_NOT_ELIGIBLE")
        occ=state.get("occupation")
        if isinstance(occ,dict) and occ.get("available") is True:
            if secondary!=0xffff and not any(isinstance(l,dict) and l.get("index")==secondary for l in (occ.get("laws") or [])):
                raise ValueError("OCCUPATION_SET_LAW_NOT_ELIGIBLE")
            if parameter>0:
                oc_row=next((c for c in (occ.get("occupied_countries") or []) if isinstance(c,dict) and c.get("country_id")==parameter),None)
                if oc_row is None:
                    raise ValueError("OCCUPATION_COUNTRY_NOT_OCCUPIED")
                avail_l=oc_row.get("available_law_indices")
                if secondary!=0xffff and isinstance(avail_l,list) and secondary not in avail_l:
                    raise ValueError("OCCUPATION_SET_LAW_NOT_ELIGIBLE")
    if operation=="occupation.set_garrison_template":
        pol_dom=state.get("politics") or {}
        if "unit" in decision or not 0<=parameter<=32767 or (not 0<=secondary<=255 and secondary!=0xffff) or (parameter==0 and secondary==0xffff) or pol_dom.get("occupation_supported") is not True:
            raise ValueError("OCCUPATION_SET_TEMPLATE_NOT_ELIGIBLE")
        occ=state.get("occupation")
        if isinstance(occ,dict) and occ.get("available") is True:
            if secondary!=0xffff and not any(isinstance(t,dict) and t.get("index")==secondary for t in (occ.get("garrison_templates") or [])):
                raise ValueError("OCCUPATION_SET_TEMPLATE_NOT_ELIGIBLE")
            if parameter>0 and not any(isinstance(c,dict) and c.get("country_id")==parameter for c in (occ.get("occupied_countries") or [])):
                raise ValueError("OCCUPATION_COUNTRY_NOT_OCCUPIED")
    if operation=="mio.observe":
        prd_dom=state.get("production") or {}
        if "unit" in decision or parameter!=0 or secondary!=0 or prd_dom.get("mio_traits_supported") is not True:
            raise ValueError("MIO_TRAITS_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="mio.unlock_trait":
        prd_dom=state.get("production") or {}
        if "unit" in decision or not 0<=parameter<=255 or not 0<=secondary<=63 or prd_dom.get("mio_traits_supported") is not True:
            raise ValueError("MIO_TRAIT_NOT_UNLOCKABLE")
        mio_st=state.get("mio")
        if isinstance(mio_st,dict) and mio_st.get("available") is True:
            m_row=next((m for m in (mio_st.get("mios") or []) if isinstance(m,dict) and m.get("index")==parameter),None)
            if not m_row or int(m_row.get("available_trait_points") or 0)<=0:
                raise ValueError("MIO_TRAIT_NOT_UNLOCKABLE")
            t_row=next((t for t in (m_row.get("traits") or []) if isinstance(t,dict) and t.get("index")==secondary),None)
            if not t_row or t_row.get("can_unlock") is not True:
                raise ValueError("MIO_TRAIT_NOT_UNLOCKABLE")
    if operation=="research.start_special_project":
        sp=((state.get("research") or {}).get("special_projects") or {})
        if "unit" in decision or sp.get("available") is not True or sp.get("start_project_supported") is not True or not 1<=parameter<=0x7fffffff or not 0<=secondary<=255:
            raise ValueError("SPECIAL_PROJECT_START_NOT_ELIGIBLE")
        fac=next((f for f in (sp.get("facilities") or []) if isinstance(f,dict) and f.get("id")==parameter),None)
        if not fac or fac.get("has_active_project") is True or int(fac.get("assigned_scientist_id") or 0)<=0:
            raise ValueError("SPECIAL_PROJECT_START_NOT_ELIGIBLE")
        proj=next((p for p in (sp.get("projects") or []) if isinstance(p,dict) and p.get("index")==secondary),None)
        if not proj or proj.get("completed") is True or proj.get("can_start") is False:
            raise ValueError("SPECIAL_PROJECT_START_NOT_ELIGIBLE")
    if operation=="intelligence.observe":
        pol_dom=state.get("politics") or {}
        if "unit" in decision or parameter!=0 or secondary!=0 or pol_dom.get("intelligence_supported") is not True:
            raise ValueError("INTELLIGENCE_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="intelligence.create_agency":
        pol_dom=state.get("politics") or {}
        if "unit" in decision or parameter!=0 or secondary!=0 or pol_dom.get("intelligence_supported") is not True:
            raise ValueError("INTELLIGENCE_CREATE_AGENCY_NOT_ELIGIBLE")
        intel_st=state.get("intelligence")
        if isinstance(intel_st,dict) and intel_st.get("available") is True:
            ag=intel_st.get("agency") or {}
            if ag.get("created") is True or ag.get("in_creation") is True or ag.get("can_create") is False:
                raise ValueError("INTELLIGENCE_CREATE_AGENCY_NOT_ELIGIBLE")
    if operation=="intelligence.upgrade_agency":
        pol_dom=state.get("politics") or {}
        if "unit" in decision or not 1<=parameter<=64 or secondary!=0 or pol_dom.get("intelligence_supported") is not True:
            raise ValueError("INTELLIGENCE_UPGRADE_NOT_ELIGIBLE")
        intel_st=state.get("intelligence")
        if isinstance(intel_st,dict) and intel_st.get("available") is True:
            u_row=next((u for u in (intel_st.get("upgrades") or []) if isinstance(u,dict) and u.get("index")==parameter),None)
            if not u_row or u_row.get("can_start") is not True:
                raise ValueError("INTELLIGENCE_UPGRADE_NOT_ELIGIBLE")
    if operation=="intelligence.recruit_operative":
        pol_dom=state.get("politics") or {}
        if "unit" in decision or not 0<=parameter<=15 or secondary!=0 or pol_dom.get("intelligence_supported") is not True:
            raise ValueError("INTELLIGENCE_RECRUIT_NOT_ELIGIBLE")
        intel_st=state.get("intelligence")
        if isinstance(intel_st,dict) and intel_st.get("available") is True:
            ag=intel_st.get("agency") or {}
            recs=intel_st.get("recruitable_operatives") or []
            if ag.get("created") is not True or int(ag.get("free_operative_slots") or 0)<=0 or parameter>=len(recs):
                raise ValueError("INTELLIGENCE_RECRUIT_NOT_ELIGIBLE")
    if operation=="intelligence.assign_operative_mission":
        pol_dom=state.get("politics") or {}
        op_unit=decision.get("unit")
        if (pol_dom.get("intelligence_supported") is not True or parameter!=0 or not 0<=secondary<=0xffffffff or
                ((secondary>>24)&0xff)>8 or not isinstance(op_unit,str) or not re.fullmatch(r"[0-9a-f]{16}",op_unit) or not int(op_unit,16)):
            raise ValueError("INTELLIGENCE_MISSION_NOT_ELIGIBLE")
        intel_st=state.get("intelligence")
        if isinstance(intel_st,dict) and intel_st.get("available") is True:
            if not any(isinstance(o,dict) and str(o.get("id","")).lower()==op_unit for o in (intel_st.get("operatives") or [])):
                raise ValueError("INTELLIGENCE_MISSION_NOT_ELIGIBLE")
    if operation=="intelligence.start_operation":
        from act import encode_intel_operation_spec
        pol_dom=state.get("politics") or {}
        if "unit" in decision or parameter!=0 or secondary!=0 or pol_dom.get("intelligence_supported") is not True:
            raise ValueError("INTEL_OPERATION_SPEC_INVALID")
        encode_intel_operation_spec(decision.get("intel_op_spec"))
    if operation in ("intelligence.set_decryption","intelligence.activate_decryption"):
        pol_dom=state.get("politics") or {}
        if ("unit" in decision or pol_dom.get("intelligence_supported") is not True or not 1<=parameter<=32767 or
                (secondary not in (0,1) if operation=="intelligence.set_decryption" else secondary!=0)):
            raise ValueError("CRYPTOLOGY_NOT_ELIGIBLE")
        intel_st=state.get("intelligence")
        if isinstance(intel_st,dict) and intel_st.get("available") is True:
            cr=intel_st.get("cryptology") or {}
            if cr.get("available") is True and operation=="intelligence.set_decryption" and secondary==1 and cr.get("active") is not True:
                raise ValueError("CRYPTOLOGY_NOT_ACTIVE")
            if cr.get("available") is True and operation=="intelligence.activate_decryption":
                trow=next((t for t in (cr.get("targets") or []) if isinstance(t,dict) and t.get("country_id")==parameter),None)
                if not trow or trow.get("can_activate_bonus") is not True:
                    raise ValueError("CRYPTOLOGY_NOT_READY_TO_ACTIVATE")
    if operation=="politics.change_subject_autonomy":
        pol_dom=state.get("politics") or {}
        if "unit" in decision or pol_dom.get("autonomy_supported") is not True or not 1<=parameter<=32767 or secondary not in (0,1):
            raise ValueError("AUTONOMY_CHANGE_NOT_ELIGIBLE")
        sa=pol_dom.get("subjects_autonomy") or {}
        if sa.get("available") is True:
            if secondary==0:
                srow=next((s for s in (sa.get("subjects") or []) if isinstance(s,dict) and s.get("country_id")==parameter),None)
                if not srow or srow.get("can_lower_autonomy") is not True:
                    raise ValueError("AUTONOMY_CHANGE_NOT_ELIGIBLE")
            else:
                own_cid=(snapshot.get("state") or {}).get("player_country",{}).get("id")
                own_aut=sa.get("own_autonomy") or {}
                if parameter!=own_cid or sa.get("is_subject") is not True or own_aut.get("can_raise_autonomy") is not True:
                    raise ValueError("AUTONOMY_CHANGE_NOT_ELIGIBLE")
    if operation in ("military.naval_invasion_create","military.paradrop_create"):
        from act import encode_invasion_spec
        armies=(state.get("military") or {}).get("armies") or {}
        if ("unit" in decision or operation not in (armies.get("supported_actions") or []) or
                not 1<=parameter<=4096 or not 1<=secondary<=100000 or
                not any(isinstance(a,dict) and a.get("index")==parameter for a in (armies.get("targets") or []))):
            raise ValueError("INVASION_OR_PARADROP_NOT_ELIGIBLE")
        encode_invasion_spec(decision.get("invasion_spec"),is_paradrop=(operation=="military.paradrop_create"))
    if operation=="military.activate_ability":
        armies=(state.get("military") or {}).get("armies") or {}
        cmds=((state.get("military") or {}).get("commanders") or {}).get("targets") or []
        if "unit" in decision or operation not in (armies.get("supported_actions") or []) or not 1<=parameter<=4096 or not 0<=secondary<=0x1ffff:
            raise ValueError("MILITARY_ABILITY_NOT_ELIGIBLE")
        crow=next((c for c in cmds if isinstance(c,dict) and c.get("index")==parameter),None)
        if not crow:raise ValueError("MILITARY_ABILITY_NOT_ELIGIBLE")
        ldr=crow.get("leader") or {}
        abs_list=crow.get("abilities") if isinstance(crow.get("abilities"),list) else ldr.get("abilities")
        if isinstance(abs_list,list) and not (secondary&0x10000):
            ab_row=next((a for a in abs_list if isinstance(a,dict) and a.get("index")==(secondary&0xffff)),None)
            if not ab_row or ab_row.get("can_activate") is not True:
                raise ValueError("MILITARY_ABILITY_NOT_ELIGIBLE")
    if operation=="military.cancel_training":
        armies=(state.get("military") or {}).get("armies") or {}
        if "unit" in decision or operation not in (armies.get("supported_actions") or []) or not 0<=parameter<1024 or not 0<=secondary<=1024:
            raise ValueError("CANCEL_TRAINING_NOT_ELIGIBLE")
    if operation=="military.template_duplicate":
        armies=(state.get("military") or {}).get("armies") or {}
        tmpls=((state.get("military") or {}).get("training") or {}).get("templates") or []
        if "unit" in decision or operation not in (armies.get("supported_actions") or []) or secondary!=0 or not 0<=parameter<256 or (tmpls and parameter>=len(tmpls)):
            raise ValueError("TEMPLATE_DUPLICATE_NOT_ELIGIBLE")
    if operation=="military.leader_learn_trait":
        armies=(state.get("military") or {}).get("armies") or {}
        cmds=((state.get("military") or {}).get("commanders") or {}).get("targets") or []
        if "unit" in decision or operation not in (armies.get("supported_actions") or []) or not 1<=parameter<=4096 or not 0<=secondary<256:
            raise ValueError("LEADER_LEARN_TRAIT_NOT_ELIGIBLE")
        crow=next((c for c in cmds if isinstance(c,dict) and c.get("index")==parameter),None)
        if not crow:raise ValueError("LEADER_LEARN_TRAIT_NOT_ELIGIBLE")
        ldr=crow.get("leader") or {}
        slots_avail=crow.get("available_trait_slots") if "available_trait_slots" in crow else ldr.get("available_trait_slots")
        if int(slots_avail or 0)<=0:
            raise ValueError("LEADER_LEARN_TRAIT_NOT_ELIGIBLE")
        lt_list=crow.get("learnable_traits") if isinstance(crow.get("learnable_traits"),list) else ldr.get("learnable_traits")
        if isinstance(lt_list,list):
            trow=next((t for t in lt_list if isinstance(t,dict) and t.get("index")==secondary),None)
            if not trow or trow.get("affordable") is not True:
                raise ValueError("LEADER_LEARN_TRAIT_NOT_ELIGIBLE")
    if operation in ("production.swap_variant","production.set_conversion"):
        prd_dom=state.get("production") or {}
        if ("unit" in decision or prd_dom.get("swap_convert_supported") is not True or not 0<=parameter<2048 or
                (not 0<=secondary<4096 if operation=="production.swap_variant" else secondary not in (0,1))):
            raise ValueError("PRODUCTION_SWAP_OR_CONVERT_NOT_ELIGIBLE")
        lrow=next((l for l in (prd_dom.get("lines") or []) if isinstance(l,dict) and l.get("line")==parameter),None)
        if not lrow:raise ValueError("PRODUCTION_SWAP_OR_CONVERT_NOT_ELIGIBLE")
        if operation=="production.set_conversion":
            if lrow.get("can_convert") is not True or (secondary==1 and lrow.get("has_convertible_stockpile") is not True) or bool(lrow.get("converting"))==bool(secondary):
                raise ValueError("PRODUCTION_SWAP_OR_CONVERT_NOT_ELIGIBLE")
    if operation in ("production.create_naval","production.assign_dockyards"):
        prd_dom=state.get("production") or {}
        if ("unit" in decision or prd_dom.get("naval_production_supported") is not True or
                ((not 0<=parameter<4096 or secondary!=0) if operation=="production.create_naval" else (not 0<=parameter<2048 or not 0<=secondary<=15))):
            raise ValueError("NAVAL_PRODUCTION_NOT_ELIGIBLE")
        if operation=="production.create_naval":
            nch=prd_dom.get("naval_choices")
            if isinstance(nch,list) and not any(isinstance(c,dict) and c.get("equipment")==parameter for c in nch):
                raise ValueError("NAVAL_PRODUCTION_NOT_ELIGIBLE")
        else:
            nlns=prd_dom.get("naval_lines")
            if isinstance(nlns,list) and not any(isinstance(l,dict) and l.get("line")==parameter for l in nlns):
                raise ValueError("NAVAL_PRODUCTION_NOT_ELIGIBLE")
    if operation=="mio.set_policy":
        prd_dom=state.get("production") or {}
        if "unit" in decision or prd_dom.get("mio_traits_supported") is not True or not 0<=parameter<256 or (not 0<=secondary<64 and secondary!=0xffff):
            raise ValueError("MIO_SET_POLICY_NOT_ELIGIBLE")
        mio_st=state.get("mio")
        if isinstance(mio_st,dict) and mio_st.get("available") is True:
            mrow=next((m for m in (mio_st.get("mios") or []) if isinstance(m,dict) and m.get("index")==parameter),None)
            if not mrow or int(mrow.get("policy_cooldown_days") or 0)>0:
                raise ValueError("MIO_SET_POLICY_NOT_ELIGIBLE")
            if secondary!=0xffff:
                prow=next((p for p in (mrow.get("policies") or []) if isinstance(p,dict) and p.get("index")==secondary),None)
                if not prow or prow.get("can_attach") is not True:
                    raise ValueError("MIO_SET_POLICY_NOT_ELIGIBLE")
    if operation in ("construction.queue_province","construction.build_railway"):
        con_dom=state.get("construction") or {}
        if "unit" in decision or con_dom.get("province_and_railway_supported") is not True:
            raise ValueError("CONSTRUCTION_PROVINCE_OR_RAILWAY_NOT_ELIGIBLE")
        if operation=="construction.queue_province":
            pb=con_dom.get("province_building_types") or {}
            if not 1<=parameter<=100000 or not 1<=secondary<=65535 or (pb and secondary not in pb.values()):
                raise ValueError("CONSTRUCTION_PROVINCE_OR_RAILWAY_NOT_ELIGIBLE")
        else:
            provs=decision.get("provinces")
            if not 1<=parameter<=5 or secondary!=0 or not isinstance(provs,list) or not 2<=len(provs)<=256 or any(type(p)is not int or not 1<=p<=100000 for p in provs):
                raise ValueError("CONSTRUCTION_PROVINCE_OR_RAILWAY_NOT_ELIGIBLE")
    if operation in ("diplomacy.faction_action","diplomacy.send_volunteers","diplomacy.recall_volunteers","diplomacy.send_lend_lease"):
        pol_dom=state.get("politics") or {}
        if "unit" in decision or pol_dom.get("plan1_diplomacy_supported") is not True:
            raise ValueError("PLAN1_DIPLOMACY_NOT_ELIGIBLE")
        if operation=="diplomacy.faction_action":
            if not 0<=parameter<=32767 or not 0<=secondary<15:raise ValueError("PLAN1_DIPLOMACY_NOT_ELIGIBLE")
        elif operation=="diplomacy.send_volunteers":
            if not 1<=parameter<=32767 or secondary not in (0,1):raise ValueError("PLAN1_DIPLOMACY_NOT_ELIGIBLE")
            if "selected_units" in decision:
                from act import encode_volunteers_spec
                encode_volunteers_spec(decision.get("selected_units"))
        elif operation=="diplomacy.recall_volunteers":
            if not 1<=parameter<=32767 or secondary!=0:raise ValueError("PLAN1_DIPLOMACY_NOT_ELIGIBLE")
        elif operation=="diplomacy.send_lend_lease":
            from act import encode_send_ll_spec
            if not 1<=parameter<=32767 or secondary!=0:raise ValueError("PLAN1_DIPLOMACY_NOT_ELIGIBLE")
            encode_send_ll_spec(decision.get("send_ll_spec"))
    if operation=="market.sell":
        pol_dom=state.get("politics") or {}
        if "unit" in decision or pol_dom.get("market_sell_supported") is not True or not 0<=parameter<4096 or not 0<=secondary<=0xffffffff:
            raise ValueError("MARKET_SELL_NOT_ELIGIBLE")
    if operation=="politics.release_nation":
        pol_dom=state.get("politics") or {}
        if "unit" in decision or pol_dom.get("release_nation_supported") is not True or not 1<=parameter<=32767 or not 0<=secondary<=7:
            raise ValueError("RELEASE_NATION_NOT_ELIGIBLE")
        rels=pol_dom.get("releasable_countries")
        if isinstance(rels,list):
            rrow=next((r for r in rels if isinstance(r,dict) and r.get("country_id")==parameter),None)
            want_ret=bool(secondary&4)
            if not rrow or (rrow.get("can_return_territory") if want_ret else rrow.get("can_release")) is not True:
                raise ValueError("RELEASE_NATION_NOT_ELIGIBLE")
    if operation=="intelligence.become_spymaster":
        pol_dom=state.get("politics") or {}
        if "unit" in decision or parameter!=0 or secondary!=0 or pol_dom.get("intelligence_supported") is not True:
            raise ValueError("INTELLIGENCE_SPYMASTER_NOT_ELIGIBLE")
        intel_st=state.get("intelligence")
        if isinstance(intel_st,dict) and intel_st.get("available") is True:
            ag=intel_st.get("agency") or {}
            if ag.get("created") is not True or ag.get("is_spymaster") is True:
                raise ValueError("INTELLIGENCE_SPYMASTER_NOT_ELIGIBLE")
    if operation=="market.observe":
        diplomacy=state.get("politics",{}).get("diplomacy",{})
        if "unit" in decision or parameter!=0 or secondary!=0 or diplomacy.get("available") is not True or operation not in (diplomacy.get("supported_actions") or []):
            raise ValueError("MARKET_OBSERVE_UNAVAILABLE_OR_INVALID_INPUT")
    if operation=="market.purchase":
        diplomacy=state.get("politics",{}).get("diplomacy",{})
        mkt=state.get("market")
        if ("unit" in decision or not 1<=parameter<=256 or secondary<0 or secondary>0xffffffff or ((secondary>>24)&0xff)>15 or
                diplomacy.get("available") is not True or operation not in (diplomacy.get("supported_actions") or []) or
                not isinstance(mkt,dict) or mkt.get("available") is not True or mkt.get("purchase_supported") is not True or
                mkt.get("world")!=snapshot["world"]["incarnation"] or mkt.get("action_revision")!=snapshot["action_revision"] or
                not any(isinstance(o,dict) and o.get("index")==parameter for o in (mkt.get("offers") or []))):
            raise ValueError("MARKET_PURCHASE_QUOTE_REQUIRED_OR_STALE_OR_INVALID")
    if operation in ('military.offensive_create_selected','military.offensive_delete','military.offensive_options','military.offensive_create','military.plan_enable','military.plan_disable','military.frontline_options','military.frontline_create','military.frontline_delete'):
        catalog=state.get('military',{}).get('armies',{});target=next((x for x in catalog.get('targets',[])if x.get('index')==parameter),None)
        if ('unit' in decision or catalog.get('capability_catalog_version')!=1 or catalog.get('catalog_complete')is not True or operation not in catalog.get('supported_actions',[]) or not target):raise ValueError('FRONTLINE_CURRENT_ARMY_REQUIRED')
        if operation in ('military.frontline_options','military.offensive_options') and secondary:raise ValueError('FRONTLINE_OPTIONS_NO_CHOICE')
        if operation in ('military.offensive_create','military.offensive_create_selected'):
            options=state.get('offensive_options',{});context=options.get('context',{})
            if (any(context.get(k)!=snapshot.get(k)for k in ('session','world','action_revision')) or options.get('army_id')!=target.get('id') or options.get('army_index')!=parameter or not any(x.get('index')==secondary for x in options.get('options',[]))):raise ValueError('OFFENSIVE_OPTIONS_REQUIRED_OR_STALE')
        if operation=='military.offensive_create_selected':
            selected=decision.get('selected_units')
            from act import encode_offensive_selection
            encode_offensive_selection(selected,1,1,1,1,parameter,secondary)
            if not set(selected)<=set(target.get('members',[])):raise ValueError('OFFENSIVE_SELECTED_CURRENT_ARMY_REQUIRED')
        if operation=='military.frontline_create':
            options=state.get('frontline_options',{});context=options.get('context',{})
            if (any(context.get(k)!=snapshot.get(k)for k in ('session','world','action_revision')) or options.get('army_id')!=target.get('id') or options.get('army_index')!=parameter or not any(x.get('index')==secondary for x in options.get('options',[]))):raise ValueError('FRONTLINE_OPTIONS_REQUIRED_OR_STALE')
            if options.get('can_create')is not True:raise ValueError('FRONTLINE_CREATE_NOT_ALLOWED')
        if operation in ('military.plan_enable','military.plan_disable'):
            root=next((x for x in target.get('frontline_roots',{}).get('orders',[])if x.get('id')==secondary),None)
            if root is None and target.get('battle_plan_tree',{}).get('available')is True:root=next((x for x in target['battle_plan_tree']['orders']if x.get('id')==secondary and x.get('auxiliary')is False and not x.get('fallback') and x.get('native_type')in (1,2)),None)
            if (not root or type(root.get('execution_enabled'))is not bool or root['execution_enabled']==(operation=='military.plan_enable') or not target.get('training',{}).get('all_members_owned_flat') or target.get('training',{}).get('enabled')is not False):raise ValueError('PLAN_CURRENT_OWN_ROOT_STATE_REQUIRED')
            if operation=='military.plan_enable' and effective_guard_mode(state)=='guided':
                adv=evaluate_offensive_target_advisory(state,decision)
                if adv and adv.get('code')=='OFFENSIVE_TARGET_NOT_AT_WAR':
                    raise ValueError('OFFENSIVE_TARGET_NOT_AT_WAR')
        if operation=='military.offensive_delete':
            tree=target.get('battle_plan_tree',{});nodes=tree.get('orders',[]);node=next((x for x in nodes if x.get('id')==secondary),None)
            if (tree.get('available')is not True or not node or node.get('auxiliary')is not True or node.get('native_type')!=2 or len(node.get('provinces',[]))!=1 or any(x.get('execution_enabled')is not False for x in nodes)):raise ValueError('OFFENSIVE_DELETE_STOPPED_GROUP_REQUIRED')
        if operation=='military.frontline_delete':
            tree=target.get('battle_plan_tree',{})
            has_root=any(x.get('id')==secondary for x in target.get('frontline_roots',{}).get('orders',[]))
            if not has_root and tree.get('available') is not False:
                has_root=any(
                    isinstance(x,dict) and x.get('id')==secondary and not x.get('auxiliary')
                    and (x.get('native_type')==5 or x.get('fallback') is True)
                    for x in (tree.get('orders') or [])
                )
            if not has_root:raise ValueError('FRONTLINE_ORDER_NOT_CURRENT_OWN_ROOT')
    if operation in ('military.army_leader_options','military.army_leader_assign'):
        catalog=state.get('military',{}).get('armies',{});target=next((x for x in catalog.get('targets',[])if x.get('index')==parameter),None)
        if ('unit' in decision or catalog.get('capability_catalog_version')!=1 or catalog.get('catalog_complete')is not True or operation not in catalog.get('supported_actions',[]) or not target or (target.get('training') or {}).get('all_members_owned_flat',target.get('eligible')) is not True):raise ValueError('ARMY_LEADER_CURRENT_TARGET_REQUIRED')
        if operation=='military.army_leader_options' and secondary:raise ValueError('ARMY_LEADER_OPTIONS_NO_CHOICE')
        if operation=='military.army_leader_assign':
            options=state.get('army_leader_options',{});context=options.get('context',{})
            picked_cand=next((x for x in options.get('candidates',[])if x.get('index')==secondary),None)
            if (any(context.get(k)!=snapshot.get(k)for k in ('session','world','action_revision')) or options.get('army_id')!=target.get('id') or options.get('army_index')!=parameter or
                    (not options.get('can_remove') if secondary==0 else not picked_cand)):raise ValueError('ARMY_LEADER_OPTIONS_REQUIRED_OR_STALE')
            if secondary>0 and picked_cand:
                cur_ref=((picked_cand.get('leader') if isinstance(picked_cand,dict) else None) or {}).get('assigned_army_ref') or ''
                if cur_ref and cur_ref not in ('0000000000000000', target.get('id')):
                    raise ValueError('LEADER_ALREADY_ASSIGNED')
    if operation == "military.leader_recruit":
        mil = state.get("military") or {}
        armies = mil.get("armies") or {}
        commanders = mil.get("commanders") or {}
        if (
            "unit" in decision
            or parameter not in (1, 2)
            or secondary != 0
            or armies.get("capability_catalog_version") != 1
            or armies.get("catalog_complete") is not True
            or "military.leader_recruit" not in (armies.get("supported_actions") or [])
            or commanders.get("available") is not True
            or commanders.get("can_recruit_general" if parameter == 1 else "can_recruit_admiral") is not True
        ):
            raise ValueError("LEADER_RECRUIT_NOT_ELIGIBLE")
    if operation in (
        "military.army_create_all",
        "military.army_split_half",
        "military.leader_promote",
        "military.army_group_create",
        "military.army_group_assign",
        "military.army_group_leader_assign",
    ):
        mil = state.get("military") or {}
        armies = mil.get("armies") or {}
        groups = mil.get("army_groups") or {}
        commanders = mil.get("commanders") or {}
        if (
            "unit" in decision
            or armies.get("capability_catalog_version") != 1
            or armies.get("catalog_complete") is not True
            or operation not in (armies.get("supported_actions") or [])
        ):
            raise ValueError("ARMY_ORG_CURRENT_TARGET_REQUIRED")
        army = next((x for x in (armies.get("targets") or []) if x.get("index") == parameter), None)
        army_flat = bool(army and (army.get("training") or {}).get("all_members_owned_flat"))
        grp_idx = parameter if operation == "military.army_group_leader_assign" else secondary
        grp = next((g for g in (groups.get("targets") or []) if g.get("index") == grp_idx), None)
        if operation == "military.army_create_all":
            unass = int(mil.get("unassigned_unit_count") or 0)
            if parameter or secondary or unass <= 0:
                raise ValueError("ARMY_ORG_CURRENT_TARGET_REQUIRED")
            if effective_guard_mode(state) == "guided":
                cap_by_lid = {
                    (c.get("leader") or {}).get("id"): int((c.get("leader") or {}).get("max_divisions") or 24)
                    for c in (commanders.get("targets") or [])
                    if isinstance(c, dict) and (c.get("leader") or {}).get("id")
                }
                free_slots = 0
                has_receivable = False
                for t in (armies.get("targets") or []):
                    if isinstance(t, dict) and t.get("can_receive_unit", t.get("eligible")) is True:
                        lid = t.get("leader_ref") if "leader_ref" in t else t.get("leader")
                        cap = cap_by_lid.get(lid, 24)
                        rem = max(0, cap - len(t.get("members") or []))
                        if rem > 0:
                            has_receivable = True
                            free_slots += rem
                if has_receivable and free_slots >= unass:
                    raise ValueError("ARMY_CREATE_ALL_BLOCKED_FREE_SLOTS_EXIST")
        elif operation == "military.army_split_half":
            size = (army.get("member_count") or len(army.get("members") or [])) if army else 0
            if secondary or not army_flat or size < 2:
                raise ValueError("ARMY_ORG_CURRENT_TARGET_REQUIRED")
        elif operation == "military.leader_promote":
            cmdr = next((x for x in (commanders.get("targets") or []) if x.get("index") == parameter), None)
            ldr = (cmdr.get("leader") if isinstance(cmdr, dict) else None) or {}
            if secondary or commanders.get("available") is not True or not cmdr or ldr.get("rank_code") != 1 or not ldr.get("can_promote"):
                raise ValueError("ARMY_ORG_CURRENT_TARGET_REQUIRED")
        elif operation == "military.army_group_create":
            parent_ref = army.get("parent_army_group_ref") if army else None
            has_parent = bool(army and ((army.get("parent_army_group_index") or 0) != 0 or parent_ref not in (None, "", "0000000000000000")))
            if secondary or groups.get("available") is not True or not army or not army_flat or has_parent:
                raise ValueError("ARMY_ORG_CURRENT_TARGET_REQUIRED")
        elif operation == "military.army_group_assign":
            if groups.get("available") is not True or not army_flat:
                raise ValueError("ARMY_ORG_CURRENT_TARGET_REQUIRED")
            if secondary == 0:
                has_parent = (
                    (army.get("parent_army_group_index") or 0) != 0
                    or (army.get("parent_army_group_ref") not in (None, "", "0000000000000000"))
                )
                if not has_parent:
                    raise ValueError("ARMY_ORG_CURRENT_TARGET_REQUIRED")
            elif not grp or army.get("parent_army_group_index") == secondary:
                raise ValueError("ARMY_ORG_CURRENT_TARGET_REQUIRED")
        elif operation == "military.army_group_leader_assign":
            if groups.get("available") is not True or commanders.get("available") is not True or not grp:
                raise ValueError("ARMY_ORG_CURRENT_TARGET_REQUIRED")
            if secondary == 0:
                if grp.get("leader_ref") in (None, "", "0000000000000000"):
                    raise ValueError("ARMY_ORG_CURRENT_TARGET_REQUIRED")
            else:
                cmdr = next((x for x in (commanders.get("targets") or []) if x.get("index") == secondary), None)
                ldr = (cmdr.get("leader") if isinstance(cmdr, dict) else None) or {}
                if not cmdr or ldr.get("rank_code") != 0 or grp.get("leader_ref") == ldr.get("id"):
                    raise ValueError("ARMY_ORG_CURRENT_TARGET_REQUIRED")
                cur_ref = ldr.get("assigned_army_ref") or ""
                if cur_ref and cur_ref not in ("0000000000000000", grp.get("id")):
                    raise ValueError("LEADER_ALREADY_ASSIGNED")
    if operation=="military.army_training":
        catalog=state.get('military',{}).get('armies',{});target=next((x for x in catalog.get('targets',[])if x.get('index')==parameter),None)
        if (secondary not in (0,1) or 'unit' in decision or catalog.get('capability_catalog_version')!=1 or catalog.get('catalog_complete')is not True or 'military.army_training' not in catalog.get('supported_actions',[]) or
                not target or not target.get('training',{}).get('can_request_start' if secondary else 'can_request_stop')):raise ValueError('ARMY_TRAINING_CURRENT_SCOPE_REQUIRED')
    if operation=="military.plan_assign":
        catalog=state.get('military',{}).get('armies',{});own=next((x for x in state.get('military',{}).get('units',[])if x.get('id')==decision.get('unit')),None)
        group=own.get('exercise',{}).get('army')if own else None;target=next((x for x in catalog.get('targets',[])if group and x.get('id')==group.get('id')),None)
        node=next((x for x in target.get('battle_plan_tree',{}).get('orders',[])if x.get('id')==secondary),None)if target else None
        if (parameter or not 1<=secondary<=2147483647 or catalog.get('capability_catalog_version')!=1 or catalog.get('catalog_complete')is not True or operation not in catalog.get('supported_actions',[]) or
                not own or own.get('destination')!=0 or own.get('action',{}).get('code')!=1 or not target or target.get('can_receive_unit')is not True or
                target.get('battle_plan_tree',{}).get('available')is not True or not node or node.get('native_type')!=2 or node.get('auxiliary')is not False or node.get('fallback')is True or
                not isinstance(node.get('assigned_units'),list) or decision.get('unit')in node['assigned_units']):raise ValueError('PLAN_ASSIGN_CURRENT_OWN_UNIT_AND_PLAN_REQUIRED')
    if operation=="military.army_assign":
        catalog=state.get('military',{}).get('armies',{});target=next((x for x in catalog.get('targets',[])if x.get('index')==secondary),None)
        own=next((x for x in state.get('military',{}).get('units',[])if x.get('id')==decision.get('unit')),None)
        current=own.get('exercise',{}).get('army') if own else None
        if own and int(own.get('destination') or 0)!=0:raise ValueError('ARMY_ASSIGN_UNIT_MOVING_CANCEL_FIRST')
        if own and int((own.get('combat') or {}).get('memberships') or 0)>0:raise ValueError('ARMY_ASSIGN_UNIT_IN_COMBAT')
        if (parameter or not own or catalog.get('capability_catalog_version')!=1 or catalog.get('catalog_complete')is not True or 'military.army_assign' not in catalog.get('supported_actions',[]) or
                not target or target.get('can_receive_unit',target.get('eligible')) is not True or current and current.get('id')==target.get('id')):raise ValueError('ARMY_ASSIGN_CURRENT_TARGET_REQUIRED')
    if operation in ("military.army_create","military.exercise"):
        rows=state.get("military",{}).get("units",[]);row=next((u for u in rows if u.get("id")==decision.get("unit")),None)
        x=row.get("exercise",{}) if row else {}
        if parameter!=0 or not x.get("available") or (secondary!=0 or not x.get("can_create_army") if operation=="military.army_create" else secondary not in (0,1) or not x.get("can_request_start" if secondary else "can_request_stop")):
            raise ValueError("EXERCISE_UNIT_SCOPE_OR_STATE_NOT_AVAILABLE")
    if operation=="military.deploy":
        training=state.get("military",{}).get("training",{})
        group=next((v for v in training.get("queue",[]) if v.get("index")==parameter),None) if isinstance(training.get("queue"),list) else None
        line=next((v for v in group.get("lines",[]) if v.get("index")==secondary),None) if group else None
        if type(parameter)is not int or type(secondary)is not int or not 0<=parameter<1024 or not 0<=secondary<1024 or not training.get("available") or not line or line.get("deploy_check_available") is not True or line.get("native_deploy_allowed") is not True:
            raise ValueError("DEPLOYMENT_LINE_NOT_NATIVE_ELIGIBLE")
    if operation=="military.train":
        training=state.get("military",{}).get("training",{});templates=[t for t in training.get("templates",[])if t.get("index")==parameter]
        if not training.get("available")or len(templates)!=1 or not templates[0].get("native_queue_condition")or not 1<=secondary<=100000:
            raise ValueError("TRAINING_TEMPLATE_OR_PROVINCE_NOT_AVAILABLE")
    if operation in ("trade.modify","trade.cancel"):
        trade=state.get("production",{}).get("trade",{});matches=[c for c in trade.get("contracts",[])if c.get("id")==parameter]
        if not trade.get("available")or not trade.get("contracts_complete")or len(matches)!=1:raise ValueError("TRADE_CONTRACT_NOT_CURRENT")
        c=matches[0]
        if operation=="trade.cancel":
            if secondary or not c.get("cancel_available"):raise ValueError("TRADE_CANCEL_NOT_AVAILABLE")
        elif (not c.get("modify_available")or type(c.get("unit_step"))is not int or c["unit_step"]<1 or not 1<=secondary<=c.get("maximum_units",0) or
                (secondary%c["unit_step"] and secondary!=c.get("maximum_units"))):raise ValueError("TRADE_MODIFICATION_NOT_AVAILABLE")
    if operation=="trade.import":
        trade=state.get("production",{}).get("trade",{});offers=[q for q in trade.get("offers",[])if q.get("id")==parameter]
        if (not trade.get("available") or len(offers)!=1 or type(offers[0].get("unit_step"))is not int or offers[0]["unit_step"]<1 or not 1<=secondary<=offers[0].get("maximum_units",0) or
                (secondary%offers[0].get("unit_step",1) and secondary!=offers[0].get("maximum_units"))):
            raise ValueError("TRADE_QUOTE_NOT_CURRENT_OR_INVALID_UNITS")
    if operation=="politics.appoint_advisor":
        advisors=state.get("politics",{}).get("advisors",{})
        if secondary or not advisors.get("available") or not any(x.get("id")==parameter and x.get("can_appoint") is True and x.get("installed") is False for x in advisors.get("candidates",[])):
            raise ValueError("ADVISOR_NOT_CURRENTLY_APPOINTABLE")
    if operation=="research.close_screen":
        research=state.get("research",{})
        if ('unit' in decision or parameter or secondary or snapshot.get("mode")!="singleplayer" or
                snapshot.get("time",{}).get("paused") is not True or
                not research.get("close_screen_available") or research.get("tech_screen_open") is not True):
            raise ValueError("RESEARCH_SCREEN_NOT_OPEN_OR_UNAVAILABLE")
    if operation=="research.assign_scientist":
        res=state.get("research",{})
        sp=res.get("special_projects") if isinstance(res.get("special_projects"),dict) else {}
        facs=sp.get("facilities") if isinstance(sp.get("facilities"),list) else []
        scis=sp.get("scientists") if isinstance(sp.get("scientists"),list) else []
        fac=next((x for x in facs if isinstance(x,dict) and x.get("id")==parameter),None)
        if ('unit' in decision or not 1<=parameter<=4096 or not 0<=secondary<=4096 or
                snapshot.get("mode")!="singleplayer" or snapshot.get("time",{}).get("paused") is not True or
                sp.get("available") is not True or not fac or fac.get("has_active_project") is True):
            raise ValueError("RESEARCH_SCIENTIST_ASSIGNMENT_NOT_ELIGIBLE")
        if secondary==0:
            if int(fac.get("assigned_scientist_id") or 0)<=0:
                raise ValueError("RESEARCH_SCIENTIST_ASSIGNMENT_NOT_ELIGIBLE")
        else:
            sci=next((x for x in scis if isinstance(x,dict) and x.get("id")==secondary),None)
            if not sci or sci.get("available") is not True or sci.get("assigned") is True:
                raise ValueError("RESEARCH_SCIENTIST_ASSIGNMENT_NOT_ELIGIBLE")
    if operation=="events.dismiss_popup":
        events=state.get("events",{})
        popups=events.get("popups") if isinstance(events.get("popups"),list) else []
        if ('unit' in decision or secondary or not events.get("available") or not events.get("popups_available") or
                not events.get("dismiss_popup_available") or not any(isinstance(p,dict) and p.get("id")==parameter for p in popups)):
            raise ValueError("POPUP_NOT_FOUND_OR_UNAVAILABLE")
    if operation=="events.accept_popup":
        events=state.get("events",{})
        popups=events.get("popups") if isinstance(events.get("popups"),list) else []
        matched=next((p for p in popups if isinstance(p,dict) and p.get("id")==parameter),None)
        if ('unit' in decision or secondary or not events.get("available") or not events.get("popups_available") or
                not events.get("accept_popup_available") or not matched or matched.get("can_accept") is not True):
            raise ValueError("POPUP_ACCEPT_NOT_AVAILABLE")
    if operation in ("military.unit_disband","military.unit_change_template"):
        mil=state.get("military",{});armies=mil.get("armies",{});unit=decision.get("unit")
        units=mil.get("units") if isinstance(mil.get("units"),list) else []
        if (parameter or not isinstance(unit,str) or not re.fullmatch(r"[0-9a-f]{16}",unit) or not int(unit,16) or
                operation not in (armies.get("supported_actions") or []) or not any(isinstance(u,dict) and u.get("id")==unit for u in units)):
            raise ValueError("MILITARY_EXTRA_UNIT_NOT_ELIGIBLE")
        if operation=="military.unit_disband" and secondary:
            raise ValueError("MILITARY_EXTRA_UNIT_NOT_ELIGIBLE")
        if operation=="military.unit_change_template":
            tmpls=((mil.get("training") or {}).get("templates") or [])
            if not 0<=secondary<len(tmpls):raise ValueError("MILITARY_EXTRA_TEMPLATE_NOT_ELIGIBLE")
    if operation=="military.fallback_create":
        armies=(state.get("military") or {}).get("armies") or {}
        provs=decision.get("provinces")
        if ('unit' in decision or secondary or not 1<=parameter<=4096 or operation not in (armies.get("supported_actions") or []) or
                not any(isinstance(a,dict) and a.get("index")==parameter for a in (armies.get("targets") or [])) or
                not isinstance(provs,list) or not 1<=len(provs)<=256 or any(type(p)is not int or not 1<=p<=100000 for p in provs)):
            raise ValueError("FALLBACK_CREATE_NOT_ELIGIBLE")
    if operation=="military.area_defense_create":
        armies=(state.get("military") or {}).get("armies") or {}
        sts=decision.get("states")
        if ('unit' in decision or (secondary&~0x1fe)!=0 or not 1<=parameter<=4096 or operation not in (armies.get("supported_actions") or []) or
                not any(isinstance(a,dict) and a.get("index")==parameter for a in (armies.get("targets") or [])) or
                not isinstance(sts,list) or not 1<=len(sts)<=256 or any(type(s)is not int or not 1<=s<=32767 for s in sts)):
            raise ValueError("AREA_DEFENSE_CREATE_NOT_ELIGIBLE")
    if operation=="focus.select":
        if "unit" in decision or not 0<=parameter<32768 or secondary:
            raise ValueError("FOCUS_NOT_CURRENTLY_SELECTABLE")
        focus=state.get("focus")
        if isinstance(focus,dict):
            if focus.get("available") is False or focus.get("current") is not None:
                raise ValueError("FOCUS_NOT_CURRENTLY_SELECTABLE")
            cands=focus.get("candidates")
            if isinstance(cands,list) and not any(
                isinstance(x,dict) and x.get("focus")==parameter and x.get("selectable_now") is True
                for x in cands
            ):
                raise ValueError("FOCUS_NOT_CURRENTLY_SELECTABLE")
    if operation=="events.choose":
        events=state.get("events",{})
        matching=[e for e in events.get("events",[]) if e.get("id")==parameter]
        if not events.get("available") or not events.get("complete") or len(matching)!=1 or not any(o.get("index")==secondary and o.get("can_select") is True for o in matching[0].get("options",[])):
            raise ValueError("EVENT_CHOICE_NOT_AVAILABLE")
    if operation=="politics.select_law":
        if "unit" in decision or not 0<=parameter<32768 or secondary:
            raise ValueError("INVALID_LAW_SELECTION")
        laws=(state.get("politics") or {}).get("laws")
        if isinstance(laws,list) and laws and not any(
            isinstance(x,dict) and x.get("id")==parameter and x.get("can_select") is True and x.get("installed") is False
            for x in laws
        ):
            raise ValueError("INVALID_LAW_SELECTION")
    if operation=="politics.select_idea":
        pol=state.get("politics",{});ideas=pol.get("ideas",[])
        if "unit" in decision or secondary or not 0<=parameter<32768 or pol.get("ideas_available") is not True or not any(isinstance(x,dict) and x.get("id")==parameter and x.get("can_select") is True and x.get("installed") is False for x in ideas):
            raise ValueError("IDEA_NOT_CURRENTLY_SELECTABLE")
    if operation=="politics.replace_idea":
        pol=state.get("politics",{});ideas=pol.get("ideas",[])
        old_item=next((x for x in ideas if isinstance(x,dict) and x.get("id")==parameter),None)
        new_item=next((x for x in ideas if isinstance(x,dict) and x.get("id")==secondary),None)
        if ("unit" in decision or not 0<=parameter<32768 or not 0<=secondary<32768 or parameter==secondary or pol.get("ideas_available") is not True or
                not old_item or not new_item or old_item.get("installed") is not True or new_item.get("installed") is not False or
                new_item.get("allowed") is not True or new_item.get("available") is not True or old_item.get("group")!=new_item.get("group")):
            raise ValueError("IDEA_REPLACEMENT_NOT_ELIGIBLE")
    if operation=="officer_corps.unlock_grand_doctrine":
        doc=(state.get("politics") or {}).get("doctrines") or {}
        if "unit" in decision or secondary or not 0<=parameter<1024 or doc.get("available") is not True or not any(isinstance(x,dict) and x.get("id")==parameter and x.get("can_unlock") is True for x in (doc.get("grand_candidates") or [])):
            raise ValueError("GRAND_DOCTRINE_NOT_UNLOCKABLE")
    if operation=="officer_corps.unlock_sub_doctrine":
        doc=(state.get("politics") or {}).get("doctrines") or {}
        if "unit" in decision or secondary or parameter<0 or (parameter>>28)!=0 or doc.get("available") is not True or not any(isinstance(x,dict) and x.get("action_id")==parameter and x.get("can_unlock") is True for x in (doc.get("sub_candidates") or [])):
            raise ValueError("SUB_DOCTRINE_NOT_UNLOCKABLE")
    if operation=="production.set_mio":
        prod=state.get("production",{});lines=prod.get("lines") or [];mios=prod.get("mios") or []
        line=next((x for x in lines if isinstance(x,dict) and x.get("line")==parameter),None)
        mio=None if secondary==0xffff else next((x for x in mios if isinstance(x,dict) and x.get("id")==secondary),None)
        if ("unit" in decision or prod.get("mios_available") is not True or not 0<=parameter<2048 or (not 0<=secondary<256 and secondary!=0xffff) or
                not line or line.get("mio_change_allowed") is not True or
                (secondary==0xffff and line.get("mio_id") in (None,"","0000000000000000")) or
                (secondary!=0xffff and (not mio or mio.get("unlocked") is not True or mio.get("has_capacity") is not True or (bool(line.get("mio_id")) and line.get("mio_id")==mio.get("mio_id"))))):
            raise ValueError("PRODUCTION_MIO_NOT_ELIGIBLE")
    if operation=="military.template_update":
        tr=(state.get("military") or {}).get("training") or {}
        if ("unit" in decision or tr.get("available") is not True or tr.get("template_edit_available") is not True or
                type(parameter)is not int or parameter<0 or parameter>0xffffffff or (parameter&0xff000f00)!=0 or
                type(secondary)is not int or not 0<=secondary<=0x7fffffff):
            raise ValueError("TEMPLATE_UPDATE_NOT_ELIGIBLE")
        tmpl_idx=(parameter>>16)&0xff;grid_kind=(parameter>>12)&0xf;cell_x=(parameter>>4)&0xf;cell_y=parameter&0xf
        if grid_kind not in (0,1) or cell_y>=5 or (grid_kind==0 and cell_x>=5) or (grid_kind==1 and cell_x>=1):
            raise ValueError("TEMPLATE_UPDATE_NOT_ELIGIBLE")
        tmpl=next((t for t in (tr.get("templates") or []) if isinstance(t,dict) and t.get("index")==tmpl_idx),None)
        comp=(tmpl.get("composition") if isinstance(tmpl,dict) else None) or {}
        grid=(comp.get("regiments" if grid_kind==0 else "support") or {}) if comp.get("available") is True else {}
        cells=grid.get("cells") or []
        if not comp.get("available") or cell_x>=grid.get("width",0) or cell_y>=grid.get("height",0):
            raise ValueError("TEMPLATE_UPDATE_NOT_ELIGIBLE")
        existing=next((c for c in cells if isinstance(c,dict) and c.get("x")==cell_x and c.get("y")==cell_y),None)
        existing_id=existing.get("definition_id",0) if existing else 0
        if existing_id==secondary:
            raise ValueError("TEMPLATE_UPDATE_NOT_ELIGIBLE")
        if secondary==0:
            if not existing_id or (grid_kind==0 and len(cells)<=1):
                raise ValueError("TEMPLATE_UPDATE_NOT_ELIGIBLE")
        else:
            catalog=tr.get("sub_unit_catalog") or []
            cat_by_id={s.get("id"):s for s in catalog if isinstance(s,dict) and s.get("id") is not None}
            item=cat_by_id.get(secondary)
            if not item or item.get("can_design") is not True or item.get("unlocked") is not True or item.get("is_support")!=(grid_kind==1):
                raise ValueError("TEMPLATE_UPDATE_NOT_ELIGIBLE")
            if grid_kind==0:
                for c in cells:
                    if isinstance(c,dict) and c.get("x")==cell_x and c.get("y")!=cell_y:
                        other=cat_by_id.get(c.get("definition_id"))
                        if other is not None and other.get("category")!=item.get("category"):
                            raise ValueError("TEMPLATE_UPDATE_NOT_ELIGIBLE")
    if operation in ("time.advance","time.wait") and not 1<=parameter<=(720 if operation=="time.wait" else 24):raise ValueError("TIME_WAIT_HOURS_OUT_OF_RANGE_1_720" if operation=="time.wait" else "TIME_ADVANCE_HOURS_OUT_OF_RANGE_1_24")
    if operation=="military.frontline_create" and effective_guard_mode(state)=="guided":
        import campaign_guards as cg
        cg.check_frontline_target(state,secondary)
    if operation in ("campaign.save","campaign.load") and (not valid_slot(parameter,snapshot) or secondary):raise ValueError("INVALID_CAMPAIGN_SLOT")
    if operation=="military.cancel" and (parameter or secondary):raise ValueError("CANCEL_TAKES_UNIT_ONLY")
    return operation,parameter,secondary

def validate_load_transition(before,after,receipt):
    old=before["world"]["incarnation"];new=after["world"]["incarnation"]
    if (before["session"]!=after["session"] or type(old) is not int or type(new) is not int or new!=old+1 or
        receipt.get("status")!="completed" or receipt.get("code")!="OK" or receipt.get("world")!=new or
        receipt.get("paused") is not True or not after.get("time",{}).get("paused") or
        receipt.get("before_raw")!=before["state"]["date"]["raw"] or
        receipt.get("after_raw")!=after["state"]["date"]["raw"] or
        type(receipt.get("action_revision")) is not int or receipt["action_revision"]<0 or
        receipt["action_revision"]>after["action_revision"]):
        raise ValueError("LOAD_TRANSITION_NOT_CONFIRMED_DO_NOT_RETRY")
    return dict(before_world=old,after_world=new,before_raw=receipt["before_raw"],after_raw=receipt["after_raw"],request_id=receipt["request_id"])

def apply_decision(host,pid,state,decision):
    operation,parameter,secondary=validate_decision(state,decision)
    snapshot=state["snapshot"]
    receipt=act(host,pid,operation,parameter,snapshot=snapshot,technology=secondary,**({"selected_units":decision.get("selected_units")}if operation in ("military.offensive_create_selected","diplomacy.send_volunteers") and "selected_units" in decision else {}),**({"provinces":decision.get("provinces")}if operation in ("military.fallback_create","construction.build_railway")else {}),**({"states":decision.get("states")}if operation=="military.area_defense_create"else {}),**({"designer_spec":decision.get("designer_spec")}if operation=="equipment.create_variant"else {}),**({"intel_op_spec":decision.get("intel_op_spec")}if operation=="intelligence.start_operation"else {}),**({"invasion_spec":decision.get("invasion_spec")}if operation in ("military.naval_invasion_create","military.paradrop_create")else {}),**({"send_ll_spec":decision.get("send_ll_spec")}if operation=="diplomacy.send_lend_lease"else {}),**({"attention":decision.get("attention")} if operation=="time.wait" else {}),**({"unit":decision.get("unit")} if operation in ("intelligence.assign_operative_mission","military.unit_disband","military.unit_change_template","military.order_options","military.plan_assign","military.army_assign","military.redeploy","military.move","military.attack","military.cancel","military.army_create","military.exercise","air.training","air.assign_region","air.mission_enable","air.mission_disable","air.region_options","air.rebase_wing","air.disband_wing","navy.fleet_region_options","navy.add_fleet_region","navy.set_mission","navy.return_home","navy.set_engagement","navy.set_repair_mode","navy.refit_ship") else {}))
    after=capture(host,pid)
    if operation=="campaign.load":validate_load_transition(snapshot,after["snapshot"],receipt)
    elif after["snapshot"]["session"]!=snapshot["session"] or after["snapshot"]["world"]!=snapshot["world"]:raise ValueError("WORLD_CHANGED_AFTER_ACTION_DO_NOT_RETRY")
    if operation=='military.order_options' and receipt.get('code')=='OK':after['ordinary_order_options']=receipt['military']
    if operation=='market.observe' and receipt.get('code')=='OK' and isinstance(receipt.get('market'),dict):after['market']=receipt['market']
    if operation=='equipment.designer_observe' and receipt.get('code')=='OK' and isinstance(receipt.get('designer'),dict):after['designer']=receipt['designer']
    if operation=='occupation.observe' and receipt.get('code')=='OK' and isinstance(receipt.get('occupation'),dict):after['occupation']=receipt['occupation']
    if operation=='mio.observe' and receipt.get('code')=='OK' and isinstance(receipt.get('mio'),dict):after['mio']=receipt['mio']
    if operation=='intelligence.observe' and receipt.get('code')=='OK' and isinstance(receipt.get('intelligence'),dict):after['intelligence']=receipt['intelligence']
    return dict(decision=decision,receipt=receipt,after=after)

if __name__=="__main__":
    p=argparse.ArgumentParser(description="Bounded model decision handoff; no scripts, console or visual input")
    p.add_argument("mode",choices=("observe","apply"));p.add_argument("--host",type=Path,required=True);p.add_argument("--pid",type=int,required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--state",type=Path);p.add_argument("--decision",type=Path);a=p.parse_args()
    if a.output.exists():raise SystemExit("FRESH_OUTPUT_REQUIRED")
    try:
        if a.mode=="observe":result=capture(a.host,a.pid)
        else:
            if not a.state or not a.decision:raise ValueError("STATE_AND_DECISION_REQUIRED")
            result=apply_decision(a.host,a.pid,json.loads(a.state.read_text(encoding="utf-8")),json.loads(a.decision.read_text(encoding="utf-8")))
        a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
        print(json.dumps(dict(output=str(a.output.resolve()),status=result.get("receipt",{}).get("status","observed"),code=result.get("receipt",{}).get("code","OK"))))
        if result.get("receipt",{}).get("code","OK")!="OK":raise SystemExit(1)
    except (OSError,ValueError,TimeoutError) as error:
        print(json.dumps(dict(status="error",code=str(error))));raise SystemExit(1)

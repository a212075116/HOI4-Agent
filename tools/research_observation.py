"""Conservative empirical research-rate annotations from two structured observations."""


def build_research_xor_map(slots, candidates):
    """Build symmetric XOR adjacency map from observed research slots and candidates."""
    xor_map = {}
    for item in list(slots or []) + list(candidates or []):
        if not isinstance(item, dict):
            continue
        tid = item.get("technology_id") if "technology_id" in item else item.get("id")
        if type(tid) is not int or tid <= 0:
            continue
        peers = ((item.get("decision_info") or {}).get("requirements") or {}).get("mutually_exclusive_peers") or []
        for peer in peers:
            pid = peer.get("id") if isinstance(peer, dict) else None
            if type(pid) is int and pid > 0:
                xor_map.setdefault(tid, set()).add(pid)
                xor_map.setdefault(pid, set()).add(tid)
    return xor_map


def active_research_blocked_ids(research, xor_map=None):
    """Return (active_ids, blocked_ids, xor_map) from a research observation dict."""
    slots = research.get("slots") or [] if isinstance(research, dict) else []
    candidates = research.get("candidates") or [] if isinstance(research, dict) else []
    if xor_map is None:
        xor_map = build_research_xor_map(slots, candidates)
    active = {
        x["technology_id"]
        for x in slots
        if isinstance(x, dict) and type(x.get("technology_id")) is int and x["technology_id"] > 0
    }
    blocked = set(active)
    for aid in active:
        blocked.update(xor_map.get(aid, ()))
    return active, blocked, xor_map


def is_research_candidate_eligible(choice, blocked_ids=(), *, require_native_flag=True):
    """Return True if a research candidate row is eligible to start or replace into a slot."""
    if not isinstance(choice, dict):
        return False
    if require_native_flag and choice.get("native_start_check_passed") is not True:
        return False
    if choice.get("native_start_check_passed") is False:
        return False
    cid = choice.get("id")
    if type(cid) is not int or cid in blocked_ids:
        return False
    di = choice.get("decision_info") or {}
    if di.get("completion_threshold_reached") is True:
        return False
    if (di.get("requirements") or {}).get("xor_blocked") is True:
        return False
    return True


def annotate_research_rates(before, after, elapsed_hours):
    if not isinstance(after,dict):return
    new=after.get('research',{});new_slots=new.get('slots') if isinstance(new,dict) else None
    if isinstance(new_slots,list):
        for row in new_slots:
            if isinstance(row,dict):row.pop('empirical_progress',None)
    if type(elapsed_hours) is not int or elapsed_hours < 72 or not isinstance(before,dict):return
    previous=before.get('snapshot',{});current=after.get('snapshot',{})
    if not isinstance(previous,dict) or not isinstance(current,dict):return
    if previous.get('session')!=current.get('session') or previous.get('world')!=current.get('world'):return
    session=current.get('session');world=current.get('world')
    if (not isinstance(session,dict) or not isinstance(session.get('id'),str) or not session['id'] or
        not isinstance(world,dict) or type(world.get('incarnation')) is not int or world['incarnation']<1):return
    pstate=previous.get('state');cstate=current.get('state')
    if not isinstance(pstate,dict) or not isinstance(cstate,dict):return
    pdate=pstate.get('date');cdate=cstate.get('date')
    if not isinstance(pdate,dict) or not isinstance(cdate,dict):return
    a=pdate.get('raw');b=cdate.get('raw')
    if type(a) is not int or type(b) is not int or b-a!=elapsed_hours:return
    old=before.get('research',{})
    if not isinstance(old,dict) or not isinstance(new,dict):return
    old_slots=old.get('slots');new_slots=new.get('slots')
    if not isinstance(old_slots,list) or not isinstance(new_slots,list):return
    old_by_slot={}
    for row in old_slots:
        if not isinstance(row,dict) or type(row.get('slot')) is not int or not 0<=row['slot']<16 or row['slot'] in old_by_slot:return
        old_by_slot[row['slot']]=row
    seen=set()
    for row in new_slots:
        if not isinstance(row,dict) or type(row.get('slot')) is not int or not 0<=row['slot']<16 or row['slot'] in seen:return
        seen.add(row['slot'])
    for row in new_slots:
        prior=old_by_slot.get(row['slot']);info=row.get('decision_info')
        if (not isinstance(prior,dict) or type(row.get('technology_id')) is not int or row['technology_id']<=0 or
            type(prior.get('technology_id')) is not int or prior['technology_id']!=row['technology_id'] or not isinstance(info,dict) or info.get('available') is not True):continue
        start=prior.get('progress_raw');end=row.get('progress_raw');remaining=info.get('remaining_work_raw')
        if (type(start) is not int or type(end) is not int or start<0 or end<start or end>10000000000000 or
            not isinstance(remaining,str) or not remaining.isascii() or not remaining.isdecimal()):continue
        left=int(remaining);gain=end-start
        if left>10000000000000 or gain>10000000000000:continue
        result={'available':True,'scope':'same_session_world_slot_technology_observed_history',
                'window_hours':elapsed_hours,'start_raw':a,'end_raw':b,'fixed_scale':100000,'progress_gained_raw':str(gain),
                'average_work_per_day_raw':str(gain*24//elapsed_hours),'projection_available':False,
                'estimated_days_at_observed_rate':None,'native_calendar_eta':False,
                'limitations':['historical_average_not_native_eta','future_speed_bonus_and_ahead_penalty_may_change']}
        if gain>0 and left>0:
            denominator=gain*24;result['estimated_days_at_observed_rate']=(left*elapsed_hours+denominator-1)//denominator
            result['projection_available']=True
        row['empirical_progress']=result

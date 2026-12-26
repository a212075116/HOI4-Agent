"""Shared validation and intra-batch working-state delta helpers for batched PlayerSession turns."""
import copy
import time

import op_registry
import division_commands

MAX_BATCH_ACTIONS = 16

OPTION_RECEIPT_FIELDS = dict(op_registry.OPTION_RECEIPT_FIELDS)
UNIT_ALLOWED_OPERATIONS = op_registry.UNIT_ALLOWED_OPERATIONS

ALLOWED_DECISION_FIELDS = frozenset({
    "operation",
    "parameter",
    "secondary",
    "world",
    "action_revision",
    "reason",
    "unit",
    "attention",
    "selected_units",
    "provinces",
    "states",
    "designer_spec",
    "intel_op_spec",
    "invasion_spec",
    "send_ll_spec",
    "division_spec",
})

REQUIRES_INITIAL_REVISION_OPERATIONS = op_registry.REQUIRES_INITIAL_REVISION_OPERATIONS
TERMINAL_BATCH_OPERATIONS = op_registry.TERMINAL_BATCH_OPERATIONS


def validate_decision_envelope(decision):
    """Validate basic per-decision structure, reason string, and integer context fields."""
    if not isinstance(decision, dict):
        raise ValueError("DECISION_OBJECT_REQUIRED")
    if set(decision) - ALLOWED_DECISION_FIELDS:
        raise ValueError("UNKNOWN_DECISION_FIELD")
    op = decision.get("operation")
    if "selected_units" in decision and op not in ("military.offensive_create_selected", "diplomacy.send_volunteers"):
        raise ValueError("SELECTED_UNITS_ONLY_FOR_SELECTED_OFFENSIVE")
    if "provinces" in decision and op not in ("military.fallback_create", "construction.build_railway"):
        raise ValueError("PROVINCES_ONLY_FOR_FALLBACK_CREATE")
    if "states" in decision and op != "military.area_defense_create":
        raise ValueError("STATES_ONLY_FOR_AREA_DEFENSE_CREATE")
    if "designer_spec" in decision and op != "equipment.create_variant":
        raise ValueError("DESIGNER_SPEC_ONLY_FOR_CREATE_VARIANT")
    if "intel_op_spec" in decision and op != "intelligence.start_operation":
        raise ValueError("INTEL_OP_SPEC_ONLY_FOR_START_OPERATION")
    if "invasion_spec" in decision and op not in ("military.naval_invasion_create", "military.paradrop_create"):
        raise ValueError("INVASION_SPEC_ONLY_FOR_INVASION_OR_PARADROP")
    if "send_ll_spec" in decision and op != "diplomacy.send_lend_lease":
        raise ValueError("SEND_LL_SPEC_ONLY_FOR_SEND_LEND_LEASE")
    if "division_spec" in decision and op not in division_commands.WRITES:
        raise ValueError("DIVISION_SPEC_ONLY_FOR_RENAME_OR_MEDAL")
    if op in division_commands.WRITES:
        division_commands.validate_spec(op,decision.get("division_spec"))
    if "unit" in decision and op not in UNIT_ALLOWED_OPERATIONS:
        raise ValueError("UNIT_FIELD_NOT_ALLOWED")
    reason = decision.get("reason")
    if not isinstance(reason, str) or not 0 < len(reason) <= 2000:
        raise ValueError("DECISION_REASON_REQUIRED")
    world = decision.get("world")
    rev = decision.get("action_revision")
    if type(world) is not int or type(rev) is not int:
        raise ValueError("INTEGER_CONTEXT_REQUIRED")


def validate_batch_list(session, batch, expected_world, expected_rev):
    """Validate an entire submitted batch list against limits, context, and ordering rules."""
    if not isinstance(batch, list) or not 1 <= len(batch) <= MAX_BATCH_ACTIONS:
        raise ValueError("INVALID_BATCH_DECISIONS")
    max_actions = session.record["limits"].get("actions")
    if max_actions is not None and len(batch) > (max_actions - session.record["actions"]):
        raise ValueError("ACTION_BUDGET_EXCEEDED")
    if session.deadline is not None and session.deadline - time.monotonic() < 130:
        raise ValueError("INSUFFICIENT_WALL_BUDGET_FOR_NATIVE_DEADLINE")
    planned_hours = 0
    for d in batch:
        validate_decision_envelope(d)
        if d.get("world") != expected_world:
            raise ValueError("BATCH_WORLD_MISMATCH")
    for idx, d in enumerate(batch):
        if d.get("action_revision") != expected_rev:
            raise ValueError("DECISION_CONTEXT_MISMATCH")
        op = d.get("operation")
        if op == "campaign.load":
            if len(batch) > 1:
                raise ValueError("CAMPAIGN_LOAD_CANNOT_BATCH")
            if not session.allow_campaign_load:
                raise ValueError("CAMPAIGN_LOAD_DISABLED_IN_PLAY_SESSION")
        if len(batch) > 1 and op in REQUIRES_INITIAL_REVISION_OPERATIONS and op in TERMINAL_BATCH_OPERATIONS:
            raise ValueError("BATCH_SOLO_ONLY_OP")
        if op in REQUIRES_INITIAL_REVISION_OPERATIONS and idx > 0:
            raise ValueError("BATCH_OPTION_DEPENDENT_OP_MUST_BE_FIRST")
        if op in TERMINAL_BATCH_OPERATIONS and idx < len(batch) - 1:
            raise ValueError("BATCH_TERMINAL_OP_MUST_BE_LAST")
        if op in ("time.advance", "time.wait"):
            param = d.get("parameter")
            if type(param) is int and param > 0:
                planned_hours += param
    max_hours = session.record["limits"].get("hours")
    if max_hours is not None and planned_hours > (max_hours - session.record["charged_hours"]):
        raise ValueError("GAME_HOUR_BUDGET_EXCEEDED")


def apply_optimistic_delta(working_state, operation, parameter, secondary, *, unit=None):
    """Update an in-memory working snapshot between substeps in one batch before final capture."""
    if operation in ("research.start", "research.replace"):
        research = working_state.get("research") or {}
        cand = next((c for c in (research.get("candidates") or []) if isinstance(c, dict) and c.get("id") == secondary), None)
        for slot in research.get("slots") or []:
            if slot.get("slot") == parameter:
                slot["technology_id"] = secondary
                if cand and isinstance(cand.get("decision_info"), dict):
                    slot["decision_info"] = copy.deepcopy(cand["decision_info"])
                else:
                    slot.pop("decision_info", None)
        slots_list = research.get("slots") or []
        if slots_list and all(int(s.get("technology_id") or 0) > 0 for s in slots_list if isinstance(s, dict)):
            research["tech_screen_open"] = False
    elif operation == "research.assign_scientist":
        sp = (working_state.get("research") or {}).get("special_projects")
        if isinstance(sp, dict):
            facs = sp.get("facilities") or []
            scis = sp.get("scientists") or []
            fac = next((x for x in facs if isinstance(x, dict) and x.get("id") == parameter), None)
            if fac is not None:
                prev_sid = int(fac.get("assigned_scientist_id") or 0)
                if prev_sid > 0:
                    for s in scis:
                        if isinstance(s, dict) and s.get("id") == prev_sid:
                            s["assigned"] = False
                            break
                if secondary == 0:
                    fac["assigned_scientist_id"] = 0
                    fac["assigned_scientist_key"] = ""
                else:
                    fac["assigned_scientist_id"] = secondary
                    sci = next((s for s in scis if isinstance(s, dict) and s.get("id") == secondary), None)
                    if sci is not None:
                        sci["assigned"] = True
                        fac["assigned_scientist_key"] = sci.get("key", "")
    elif operation == "focus.select":
        focus = working_state.get("focus")
        if isinstance(focus, dict):
            focus["current"] = {"focus": parameter}
            for cand in (focus.get("candidates") or []):
                if isinstance(cand, dict):
                    cand["selectable_now"] = False
    elif operation == "events.choose":
        events = working_state.get("events")
        if isinstance(events, dict) and isinstance(events.get("events"), list):
            events["events"] = [e for e in events["events"] if e.get("id") != parameter]
            events["pending_count"] = len(events["events"])
    elif operation == "events.dismiss_popup":
        events = working_state.get("events")
        if isinstance(events, dict) and isinstance(events.get("popups"), list):
            events["popups"] = [p for p in events["popups"] if not (isinstance(p, dict) and p.get("id") == parameter)]
    elif operation == "research.close_screen":
        res = working_state.get("research")
        if isinstance(res, dict):
            res["tech_screen_open"] = False
    elif operation == "politics.appoint_advisor":
        cands = ((working_state.get("politics") or {}).get("advisors") or {}).get("candidates") or []
        for c in cands:
            if c.get("id") == parameter:
                c["installed"] = True
                c["can_appoint"] = False
    elif operation == "politics.select_law":
        laws = (working_state.get("politics") or {}).get("laws") or []
        selected = next((l for l in laws if l.get("id") == parameter), None)
        if selected is not None:
            grp = selected.get("group")
            for law in laws:
                if grp is not None and law.get("group") == grp:
                    law["installed"] = (law.get("id") == parameter)
    elif operation == "politics.select_idea":
        ideas = (working_state.get("politics") or {}).get("ideas") or []
        picked = next((i for i in ideas if isinstance(i, dict) and i.get("id") == parameter), None)
        if picked is not None:
            picked["installed"] = True
            picked["can_select"] = False
            grp = picked.get("group")
            for idea in ideas:
                if grp is not None and isinstance(idea, dict) and idea.get("group") == grp:
                    cnt = int(idea.get("group_installed") or 0) + 1
                    idea["group_installed"] = cnt
                    max_slots = int(idea.get("max_slots") or 1)
                    if cnt >= max_slots:
                        idea["slot_free"] = False
                        idea["can_select"] = False
    elif operation == "politics.replace_idea":
        ideas = (working_state.get("politics") or {}).get("ideas") or []
        old_item = next((i for i in ideas if isinstance(i, dict) and i.get("id") == parameter), None)
        new_item = next((i for i in ideas if isinstance(i, dict) and i.get("id") == secondary), None)
        if old_item is not None:
            old_item["installed"] = False
        if new_item is not None:
            new_item["installed"] = True
            new_item["can_select"] = False
    elif operation == "officer_corps.unlock_grand_doctrine":
        doc = (working_state.get("politics") or {}).get("doctrines") or {}
        cands = doc.get("grand_candidates") or []
        picked = next((c for c in cands if isinstance(c, dict) and c.get("id") == parameter), None)
        if isinstance(cands, list):
            doc["grand_candidates"] = [c for c in cands if not (isinstance(c, dict) and c.get("id") == parameter)]
        if picked is not None:
            trk_id = picked.get("track_id")
            for trk in (doc.get("tracks") or []):
                if isinstance(trk, dict) and trk.get("track_id") == trk_id:
                    trk["unlocked_grand_id"] = parameter
                    trk["unlocked_grand"] = picked.get("key")
    elif operation == "officer_corps.unlock_sub_doctrine":
        doc = (working_state.get("politics") or {}).get("doctrines") or {}
        cands = doc.get("sub_candidates") or []
        picked = next((c for c in cands if isinstance(c, dict) and c.get("action_id") == parameter), None)
        trk_id = picked.get("track_id") if picked else ((parameter >> 20) & 0xff)
        slot_id = picked.get("slot") if picked else ((parameter >> 16) & 0xf)
        if isinstance(cands, list):
            doc["sub_candidates"] = [
                c for c in cands
                if not (isinstance(c, dict) and c.get("track_id") == trk_id and c.get("slot") == slot_id)
            ]
        if picked is not None:
            for trk in (doc.get("tracks") or []):
                if isinstance(trk, dict) and trk.get("track_id") == trk_id:
                    for sl in (trk.get("slots") or []):
                        if isinstance(sl, dict) and sl.get("slot") == slot_id:
                            sl["unlocked_sub_id"] = picked.get("sub_id")
                            sl["unlocked_sub"] = picked.get("key")
    elif operation == "production.set_mio":
        prod = working_state.get("production") or {}
        line = next((x for x in (prod.get("lines") or []) if isinstance(x, dict) and x.get("line") == parameter), None)
        mio = None if secondary == 0xffff else next((m for m in (prod.get("mios") or []) if isinstance(m, dict) and m.get("id") == secondary), None)
        if line is not None:
            prev_mio_id = line.get("mio_id")
            if prev_mio_id:
                for m in (prod.get("mios") or []):
                    if isinstance(m, dict) and m.get("mio_id") == prev_mio_id and isinstance(m.get("assigned_tasks"), int) and m["assigned_tasks"] > 0:
                        m["assigned_tasks"] -= 1
            if secondary == 0xffff:
                line["mio_id"] = "0000000000000000"
                line["mio_key"] = ""
            elif mio is not None:
                line["mio_id"] = mio.get("mio_id")
                line["mio_key"] = mio.get("key")
                if isinstance(mio.get("assigned_tasks"), int):
                    mio["assigned_tasks"] += 1
    elif operation == "trade.cancel":
        trade = (working_state.get("production") or {}).get("trade") or {}
        if isinstance(trade.get("contracts"), list):
            trade["contracts"] = [c for c in trade["contracts"] if c.get("id") != parameter]
    elif operation == "production.create":
        for choice in (working_state.get("production") or {}).get("equipment_choices") or []:
            if choice.get("equipment") == parameter:
                choice["already_producing"] = True
    elif operation == "production.assign":
        prod = working_state.get("production") or {}
        line = next((x for x in (prod.get("lines") or []) if isinstance(x, dict) and x.get("line") == parameter), None)
        if line is not None and type(line.get("requested_factories")) is int:
            prev = line["requested_factories"]
            avail = prod.get("available_military_factories")
            active = line.get("active_factories")
            if type(avail) is int:
                if secondary > prev:
                    delta = secondary - prev
                    prod["available_military_factories"] = avail - delta
                    if type(active) is int:
                        line["active_factories"] = active + delta
                elif secondary < prev and type(active) is int:
                    freed = max(0, min(active, prev) - secondary)
                    prod["available_military_factories"] = avail + freed
                    line["active_factories"] = active - freed
            if secondary == 0 and isinstance(prod.get("lines"), list):
                prod["lines"] = [x for x in prod["lines"] if not (isinstance(x, dict) and x.get("line") == parameter)]
            else:
                line["requested_factories"] = secondary
    elif operation == "construction.queue":
        con = working_state.get("construction") or {}
        if isinstance(con.get("queue"), list):
            con["queue"].append({"location": parameter, "type": secondary})
        avail_civ = con.get("available_civilian_factories")
        if type(avail_civ) is int and avail_civ > 0:
            con["available_civilian_factories"] = max(0, avail_civ - 15)
        civ_type = con.get("civilian_type")
        mil_type = con.get("military_type")
        loc = next((x for x in (con.get("locations") or []) if isinstance(x, dict) and x.get("id") == parameter), None)
        if loc is not None:
            if secondary == civ_type:
                loc["can_queue_civilian"] = False
            elif secondary == mil_type:
                loc["can_queue_military"] = False
            shared = (loc.get("decision_info") or {}).get("shared_slots")
            if isinstance(shared, dict) and type(shared.get("free")) is int and shared["free"] > 0:
                shared["free"] -= 1
                if shared["free"] <= 0:
                    loc["can_queue_civilian"] = False
                    loc["can_queue_military"] = False
    elif operation == "military.army_assign" and unit:
        mil = working_state.get("military") or {}
        targets = (mil.get("armies") or {}).get("targets") or []
        target = next((t for t in targets if isinstance(t, dict) and t.get("index") == secondary), None)
        own = next((u for u in (mil.get("units") or []) if isinstance(u, dict) and u.get("id") == unit), None)
        if target is not None and own is not None:
            prev_id = ((own.get("exercise") or {}).get("army") or {}).get("id")
            for t in targets:
                if t.get("id") == prev_id and isinstance(t.get("members"), list) and unit in t["members"]:
                    t["members"].remove(unit)
            if not prev_id and type(mil.get("unassigned_unit_count")) is int and mil["unassigned_unit_count"] > 0:
                mil["unassigned_unit_count"] -= 1
            own.setdefault("exercise", {})["army"] = {"id": target.get("id")}
            if isinstance(target.get("members"), list) and unit not in target["members"]:
                target["members"].append(unit)
                if type(target.get("member_count")) is int:
                    target["member_count"] = len(target["members"])
    elif operation == "military.unit_disband" and unit:
        mil = working_state.get("military") or {}
        units = mil.get("units")
        if isinstance(units, list):
            removed = None
            for i, u in enumerate(units):
                if isinstance(u, dict) and u.get("id") == unit:
                    removed = units.pop(i)
                    break
            if removed is not None:
                prev_id = ((removed.get("exercise") or {}).get("army") or {}).get("id")
                if not prev_id and type(mil.get("unassigned_unit_count")) is int and mil["unassigned_unit_count"] > 0:
                    mil["unassigned_unit_count"] -= 1
                for t in ((mil.get("armies") or {}).get("targets") or []):
                    if isinstance(t, dict) and isinstance(t.get("members"), list) and unit in t["members"]:
                        t["members"].remove(unit)
                        if type(t.get("member_count")) is int:
                            t["member_count"] = len(t["members"])
    elif operation == "military.cancel" and unit:
        units = (working_state.get("military") or {}).get("units") or []
        own = next((u for u in units if isinstance(u, dict) and u.get("id") == unit), None)
        if own is not None:
            own["destination"] = 0
            if isinstance(own.get("cancel"), dict):
                own["cancel"]["legal"] = False
    elif operation == "military.army_training":
        for target in ((working_state.get("military") or {}).get("armies") or {}).get("targets") or []:
            if target.get("index") == parameter and isinstance(target.get("training"), dict):
                target["training"]["enabled"] = bool(secondary)
                target["training"]["can_request_start"] = not bool(secondary)
                target["training"]["can_request_stop"] = bool(secondary)
                target["eligible"] = False if secondary else (target.get("orders_count", 0) == 0)

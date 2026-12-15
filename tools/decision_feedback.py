"""Actionable recovery hints and legal alternative suggestions for rejected decisions.

Reads only the currently captured structured `state`; never fabricates IDs or
mutates game state. Used by recoverable session loops to help LLMs self-correct
on the next turn without losing world/revision safety guarantees.
"""

import difflib
import hoi4_defines

RECOVERABLE_CATALOG_REASONS = frozenset({
    "ACTION_BLOCKED_BY_CAPABILITY_GATE",
    "CANCEL_NOT_CURRENTLY_LEGAL",
    "DECISION_REVISION_MISMATCH",
    "EVENT_CHOICE_NOT_AVAILABLE",
    "POPUP_NOT_FOUND_OR_UNAVAILABLE",
    "FOCUS_NOT_CURRENTLY_SELECTABLE",
    "RESEARCH_SCREEN_NOT_OPEN_OR_UNAVAILABLE",
    "RESEARCH_SCIENTIST_ASSIGNMENT_NOT_ELIGIBLE",
    "ADVISOR_NOT_CURRENTLY_APPOINTABLE",
    "INVALID_LAW_SELECTION",
    "IDEA_NOT_CURRENTLY_SELECTABLE",
    "IDEA_REPLACEMENT_NOT_ELIGIBLE",
    "GRAND_DOCTRINE_NOT_UNLOCKABLE",
    "SUB_DOCTRINE_NOT_UNLOCKABLE",
    "PRODUCTION_MIO_NOT_ELIGIBLE",
    "TEMPLATE_UPDATE_NOT_ELIGIBLE",
    "ORDER_TARGET_NOT_NATIVE_ELIGIBLE",
    "ORDER_OPTIONS_CURRENT_OWN_UNIT_REQUIRED",
    "ORDER_OPTIONS_REQUIRED_OR_STALE_OR_WRONG_UNIT",
    "UNIT_ID_REQUIRED",
    "FULL_UNIT_ID_REQUIRED",
    "DEPLOYMENT_LINE_NOT_NATIVE_ELIGIBLE",
    "TRAINING_TEMPLATE_OR_PROVINCE_NOT_AVAILABLE",
    "TRADE_CONTRACT_NOT_CURRENT",
    "TRADE_CANCEL_NOT_AVAILABLE",
    "TRADE_MODIFICATION_NOT_AVAILABLE",
    "TRADE_QUOTE_NOT_CURRENT_OR_INVALID_UNITS",
    "ARMY_ASSIGN_CURRENT_TARGET_REQUIRED",
    "ARMY_TRAINING_CURRENT_SCOPE_REQUIRED",
    "ARMY_LEADER_CURRENT_TARGET_REQUIRED",
    "ARMY_ORG_CURRENT_TARGET_REQUIRED",
    "ARMY_LEADER_OPTIONS_NO_CHOICE",
    "ARMY_LEADER_OPTIONS_REQUIRED_OR_STALE",
    "PLAN_ASSIGN_CURRENT_OWN_UNIT_AND_PLAN_REQUIRED",
    "PLAN_CURRENT_OWN_ROOT_STATE_REQUIRED",
    "FRONTLINE_CURRENT_ARMY_REQUIRED",
    "FRONTLINE_OPTIONS_NO_CHOICE",
    "FRONTLINE_OPTIONS_REQUIRED_OR_STALE",
    "FRONTLINE_CREATE_NOT_ALLOWED",
    "FRONTLINE_ORDER_NOT_CURRENT_OWN_ROOT",
    "OFFENSIVE_OPTIONS_REQUIRED_OR_STALE",
    "OFFENSIVE_SELECTED_CURRENT_ARMY_REQUIRED",
    "OFFENSIVE_DELETE_STOPPED_GROUP_REQUIRED",
    "EXERCISE_UNIT_SCOPE_OR_STATE_NOT_AVAILABLE",
    "AIR_METHOD_OR_WING_UNAVAILABLE",
    "AIR_MISSION_NOT_ELIGIBLE",
    "AIR_OPTIONS_NO_SECONDARY",
    "AIR_REGION_OPTIONS_REQUIRED_OR_STALE",
    "AIR_TRAINING_WING_NOT_ELIGIBLE",
    "NAVY_METHOD_UNAVAILABLE",
    "NAVY_TASK_FORCE_NOT_ELIGIBLE",
    "NAVY_HOME_RETURN_NOT_ELIGIBLE",
    "NAVY_FLEET_REQUIRED",
    "NAVY_OPTIONS_NO_SECONDARY",
    "NAVY_REGION_OPTIONS_REQUIRED_OR_STALE",
    "SUPPLY_MOTOR_CURRENT_OWN_NODE_REQUIRED",
    "DECISION_NOT_CURRENT_VISIBLE_CATALOG",
    "DECISION_DESCRIPTION_REQUIRED_OR_STALE_OR_INELIGIBLE",
    "DIPLOMACY_TARGET_NOT_ELIGIBLE",
    "MILITARY_ACCESS_TARGET_NOT_ELIGIBLE",
    "WAR_TARGET_NOT_CURRENT_PUBLIC_CATALOG",
    "WAR_OPTIONS_NO_STATE_PARAMETER",
    "CANCEL_CURRENT_OWN_PREPARATION_REQUIRED",
    "WAR_JUSTIFICATION_OPTIONS_REQUIRED_OR_STALE_OR_INELIGIBLE",
    "DECLARATION_CURRENT_PUBLIC_TARGET_REQUIRED",
    "DECLARATION_OPTIONS_NO_GOAL_PARAMETER",
    "DECLARATION_QUOTE_REQUIRED_OR_STALE_OR_INELIGIBLE",
    "INVALID_CAMPAIGN_SLOT",
    "CANCEL_TAKES_UNIT_ONLY",
    "WAIT_INTERVAL_UNSUPPORTED_BY_NATIVE_BUILD",
    "WAIT_UNIT_NOT_CURRENT_OWN_CATALOG",
    "WAIT_NO_SECONDARY_PARAMETER",
    "RESEARCH_START_INVALID",
    "RESEARCH_START_SLOT_OR_TECH_INELIGIBLE",
    "RESEARCH_START_CANDIDATE_NOT_ELIGIBLE",
    "RESEARCH_REPLACE_UNAVAILABLE_OR_INVALID",
    "RESEARCH_REPLACE_SLOT_INVALID",
    "RESEARCH_REPLACE_CURRENT_SELECTION_REQUIRED",
    "PRODUCTION_CREATE_PARAMETERS_INVALID",
    "PRODUCTION_CREATE_CAPABILITY_UNAVAILABLE",
    "PRODUCTION_CREATE_CHOICES_INVALID",
    "PRODUCTION_CREATE_CURRENT_CHOICE_REQUIRED",
    "PRODUCTION_CREATE_INELIGIBLE",
    "PRODUCTION_CREATE_EXPLICIT_CHOICE_REQUIRED",
    "PRODUCTION_ASSIGN_PARAMETERS_INVALID",
    "PRODUCTION_ASSIGN_LINE_NOT_FOUND",
    "PRODUCTION_ASSIGN_INSUFFICIENT_FACTORIES",
    "CONSTRUCTION_QUEUE_INVALID_REQUEST",
    "CONSTRUCTION_QUEUE_INVALID_TYPE",
    "CONSTRUCTION_QUEUE_LOCATION_NOT_ELIGIBLE",
    "PEACE_CURRENT_QUOTE_REQUIRED",
    "PEACE_OPTION_NOT_CURRENT_OR_ELIGIBLE",
    "PEACE_STEP_NOT_AVAILABLE",
    "BATCH_OPTION_DEPENDENT_OP_MUST_BE_FIRST",
    "BATCH_SOLO_ONLY_OP",
    "BATCH_TERMINAL_OP_MUST_BE_LAST",
    "CAMPAIGN_LOAD_CANNOT_BATCH",
    "INVALID_BATCH_DECISIONS",
    "COUNTRY_CAPITULATED",
    "UNRESOLVED_SETUP_ALERTS_BLOCK_TIME_WAIT",
    "WAR_DECLARATION_WITHOUT_FRONTLINE",
    "OFFENSIVE_TARGET_NOT_AT_WAR",
    "PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE",
    "PLAN_DEVIATION_FOCUS_ROUTE_CHANGE",
    "BRIEFING_UNREAD_BLOCKS_TIME_WAIT",
    "DEFENSE_STATE_PLAN_REQUIRED",
    "LEADER_RECRUIT_NOT_ELIGIBLE",
    "ARMY_CREATE_ALL_BLOCKED_FREE_SLOTS_EXIST",
    "UNASSIGNED_COMMANDER_BLOCKS_TIME_WAIT",
    "PREWAR_BORDER_DEPLOYMENT_REQUIRED",
    "CALLABLE_ALLIES_NOT_CALLED_BLOCKS_TIME_WAIT",
    "TERRITORY_LOST_FRONTLINE_REVIEW_REQUIRED",
    "ARMY_GROUP_REQUIRED_BLOCKS_TIME_WAIT",
    "NEUTRAL_FRONTLINE_BLOCKS_TIME_WAIT",
    "DIVISIONS_WITHOUT_ORDERS_BLOCK_TIME_WAIT",
    "FRONTLINE_TARGET_NOT_REAL_ENEMY",
    "ARMY_ASSIGN_UNIT_MOVING_CANCEL_FIRST",
    "ARMY_ASSIGN_UNIT_IN_COMBAT",
    "TIME_WAIT_HOURS_OUT_OF_RANGE_1_720",
    "TIME_ADVANCE_HOURS_OUT_OF_RANGE_1_24",
    "EVENT_CHOICE_REQUIRED_BEFORE_WAIT",
    "ARMY_OVER_CAP_BLOCKS_TIME_WAIT",
    "FRONTLINE_STACKED_WHILE_OTHER_FRONT_UNCOVERED",
    "UNASSIGNED_FRONTLINE_WHILE_WAR_SECTOR_UNCOVERED",
    "LEADER_ALREADY_ASSIGNED",
    "MILITARY_REDEPLOY_UNAVAILABLE_OR_INVALID_INPUT",
    "REDEPLOY_CURRENT_IDLE_OWN_UNIT_REQUIRED",
    "REDEPLOY_OBSERVED_TARGET_OR_CURRENT_FRONTIER_QUOTE_REQUIRED",
    "REDEPLOY_UNIT_IN_COMBAT",
    "REDEPLOY_TARGET_IN_COMBAT",
    "DESIGNER_UNAVAILABLE_OR_INVALID_SPEC",
    "DESIGNER_MODULE_NOT_UNLOCKED",
    "DESIGNER_MODULE_NOT_ALLOWED_IN_SLOT",
    "DESIGNER_UPGRADE_EXCEEDS_MAX",
    "MILITARY_ABILITY_NOT_ELIGIBLE",
    "CANCEL_TRAINING_NOT_ELIGIBLE",
    "TEMPLATE_DUPLICATE_NOT_ELIGIBLE",
    "LEADER_LEARN_TRAIT_NOT_ELIGIBLE",
    "PRODUCTION_SWAP_OR_CONVERT_NOT_ELIGIBLE",
    "NAVAL_PRODUCTION_NOT_ELIGIBLE",
    "MIO_SET_POLICY_NOT_ELIGIBLE",
    "AIR_LIFECYCLE_NOT_ELIGIBLE",
    "CONSTRUCTION_PROVINCE_OR_RAILWAY_NOT_ELIGIBLE",
    "PLAN1_DIPLOMACY_NOT_ELIGIBLE",
    "MARKET_SELL_NOT_ELIGIBLE",
    "RELEASE_NATION_NOT_ELIGIBLE",
    "INTELLIGENCE_SPYMASTER_NOT_ELIGIBLE",
    "UNSUPPORTED_TYPED_DECISION",
    "UNSUPPORTED_TYPED_ACTION",
})


def _guard_feedback(state, decision, reason):
    """Hints for campaign-guard rejections (campaign_guards.py)."""
    import campaign_guards as cg
    import map_and_tree_intel
    info = {}
    if reason == "CALLABLE_ALLIES_NOT_CALLED_BLOCKS_TIME_WAIT":
        rows = cg.find_callable_allies(state)
        info["callable_allies"] = rows
        info["hint"] = ("We are at war and these allies can still be called into the war. Call each pair with "
                        "diplomacy.call_ally(parameter=<ally_country_id>, secondary=<enemy_country_id>) before advancing time.")
        if rows:
            info["fix"] = {
                "operation": "diplomacy.call_ally",
                "parameter": rows[0].get("ally_country_id"),
                "secondary": rows[0].get("enemy_country_id"),
            }
    elif reason == "TERRITORY_LOST_FRONTLINE_REVIEW_REQUIRED":
        terr = ((state.get("strategic_plan") or {}).get("territory") or {})
        loc_entries = ((state.get("localization") or {}).get("entries") or {})
        raw_lost = (terr.get("lost") or [])[-24:]
        enriched_lost = []
        for row in raw_lost:
            if not isinstance(row, dict):
                continue
            item = dict(row)
            sid = item.get("state_id")
            pid = item.get("province")
            if sid and not item.get("state_name") and loc_entries.get(f"STATE_{sid}"):
                item["state_name"] = loc_entries[f"STATE_{sid}"]
            if pid and not item.get("province_name") and loc_entries.get(f"VICTORY_POINTS_{pid}"):
                item["province_name"] = loc_entries[f"VICTORY_POINTS_{pid}"]
            enriched_lost.append(item)
        info["lost_provinces"] = enriched_lost
        try:
            fi = map_and_tree_intel.analyze_frontlines(state)
            per_a = fi.get("per_army") or {}
            info["army_locations"] = [
                {
                    "army": a_idx,
                    "has_frontline": st_a.get("has_frontline"),
                    "members": st_a.get("members"),
                    "occupied_states": st_a.get("occupied_states"),
                }
                for a_idx, st_a in sorted(per_a.items())
            ][:10]
            if fi.get("unguarded_enemy_front"):
                info["unguarded_enemy_front"] = fi["unguarded_enemy_front"]
            if fi.get("wartime_front_sectors"):
                info["wartime_front_sectors"] = fi["wartime_front_sectors"]
        except Exception:
            pass
        info["hint"] = (
            "The enemy newly occupied player-controlled province(s)! Clear via EITHER: "
            "[1-step] issue a military action (frontline_create/delete, fallback_create for a rear defensive line, "
            "area_defense_create, plan_assign, move, redeploy, attack); OR "
            "[2-step IN ORDER] Step 1 call hoi4_inspect_domain(domain='military', filter_id='frontlines') "
            "(or 'theater_map' / 'borders:<TAG>') FIRST -> Step 2 ONLY AFTER Step 1 call hoi4_plan(action='update', "
            "military_and_frontline_plan=...) — no briefing read required for emergency territory ack!"
        )
    elif reason == "DEFENSE_STATE_PLAN_REQUIRED":
        due_info = cg.find_defense_plan_due(state) or {}
        cands = due_info.get("candidate_states") or []
        suggested = [c["state_id"] for c in cands if c.get("is_core") or c.get("is_frontline")][:16]
        info["defense_due"] = {k: v for k, v in due_info.items() if k != "candidate_states"}
        info["controlled_states"] = cands[:20]
        info["inspect_call"] = {"tool": "hoi4_inspect_domain", "arguments": {"domain": "military", "filter_id": "defense"}}
        info["fix"] = {"tool": "hoi4_plan", "arguments": {"action": "update", "guarded_states": suggested}}
        info["hint"] = (
            "Every 30 days (or initial wartime), declare which states must be defended via hoi4_plan(guarded_states=[...]). "
            "Provinces lost outside guarded_states will NOT block time.wait. Contiguity rule: non-core states must connect "
            "continuously from homeland without skipping intermediate states; disconnected core states are kept automatically, "
            "while disconnected non-core states are dropped. Pass [] to disable all state-loss interrupts this month."
        )
    elif reason == "ARMY_OVER_CAP_BLOCKS_TIME_WAIT":
        over_rows = cg.find_actionable_over_cap_armies(state)
        free_armies = []
        caps = {}
        for c in ((((state.get("military") or {}).get("commanders") or {}).get("targets")) or []):
            ldr = (c.get("leader") if isinstance(c, dict) else None) or {}
            if ldr.get("id"):
                caps[ldr["id"]] = ldr.get("max_divisions")
        for a in ((((state.get("military") or {}).get("armies") or {}).get("targets")) or []):
            if not isinstance(a, dict) or a.get("index") is None:
                continue
            lid = a.get("leader_ref") if "leader_ref" in a else a.get("leader")
            cap = int(caps.get(lid) or 24)
            cnt = len(a.get("members") or [])
            if cap > cnt:
                free_armies.append({"army": a["index"], "members": cnt, "max_divisions": cap, "free_slots": cap - cnt})
        info["armies_over_cap"] = over_rows
        if free_armies:
            info["armies_with_free_slots"] = free_armies[:6]
        info["hint"] = (
            "Army commander division limit exceeded (combat penalty applied)! Fix via: "
            "(1) military.army_assign(0, <target_army_with_free_slots>, unit=<sample_unit_id>) for excess non-combat "
            "divisions; OR (2) military.army_split_half(<over_army_index>, 0) / military.army_create if no free slots remain."
        )
    elif reason == "FRONTLINE_STACKED_WHILE_OTHER_FRONT_UNCOVERED":
        opts = (state.get("frontline_options") or {}).get("options") or []
        war_ids = cg.at_war_ids(state)
        assigned_sec = set()
        for a in ((((state.get("military") or {}).get("armies") or {}).get("targets")) or []):
            if isinstance(a, dict):
                for r in ((a.get("frontline_roots") or {}).get("orders") or []):
                    if isinstance(r, dict) and r.get("front_ref") is not None:
                        assigned_sec.add((r.get("front_ref"), r.get("section")))
        uncovered = []
        for o in opts:
            if not isinstance(o, dict):
                continue
            ctrls = {int(c.get("country_id")) for c in (o.get("land_adjacent_controllers") or []) if isinstance(c, dict) and c.get("country_id") is not None}
            if (ctrls & war_ids) and (o.get("front_ref"), o.get("section")) not in assigned_sec:
                uncovered.append({
                    "index": o.get("index"),
                    "provinces": o.get("province_count") or len(o.get("provinces") or []),
                    "state_names": o.get("state_names") or [],
                    "suggested_armies": o.get("suggested_armies") or 1,
                })
        info["uncovered_wartime_options"] = uncovered[:8]
        try:
            fi = map_and_tree_intel.analyze_frontlines(state)
            if fi.get("wartime_front_sectors"):
                info["wartime_front_sectors"] = fi["wartime_front_sectors"]
        except Exception:
            pass
        info["hint"] = (
            "Do NOT stack another army onto a small already-covered pocket while other wartime sector(s) still have 0 armies! "
            "Pick an uncovered wartime option index from uncovered_wartime_options first."
        )
    elif reason == "ARMY_GROUP_REQUIRED_BLOCKS_TIME_WAIT":
        info["army_groups"] = cg.find_armies_without_group(state)
        info["hint"] = ("Several armies are not in any army group while a Field Marshal is available (or a General can be "
                        "promoted). Shortcut: call hoi4_macro(macro='organize_command_hierarchy') (supports dry_run=true), "
                        "or manually run military.army_group_create(<army_index>, 0) -> military.army_group_assign -> "
                        "military.army_group_leader_assign.")
    elif reason == "NEUTRAL_FRONTLINE_BLOCKS_TIME_WAIT":
        info["neutral_frontlines"] = cg.find_neutral_frontlines(state)
        info["real_enemy_ids"] = sorted(cg.real_enemy_ids(state))
        info["hint"] = ("These armies hold frontlines facing only countries that are neither at war with us nor in war_plan "
                        "(target/expected_enemies). Delete them (military.frontline_delete) and redraw onto a real enemy, or add "
                        "that country to hoi4_plan war_plan if you truly expect war with it.")
    elif reason == "DIVISIONS_WITHOUT_ORDERS_BLOCK_TIME_WAIT":
        from episode import _supply_reserve_exempt
        info["divisions_without_orders"] = cg.find_divisions_missing_order(state, exempt=_supply_reserve_exempt(state))
        info["hint"] = ("These divisions sit in a frontline army without any order (in-game 'no orders' warning). Attach them with "
                        "military.plan_assign(0, <front_order_id>, unit=<id>) or move them to a reserve army without a frontline.")
    elif reason == "FRONTLINE_TARGET_NOT_REAL_ENEMY":
        info["real_enemy_ids"] = sorted(cg.real_enemy_ids(state))
        info["hint"] = ("Frontlines may only face real enemies: countries at war with us, war_plan targets/expected_enemies or "
                        "justification targets. Pick an option whose land_adjacent_controllers include one, or update war_plan first.")
    elif reason == "UNASSIGNED_FRONTLINE_WHILE_WAR_SECTOR_UNCOVERED":
        idle_info = cg.find_idle_armies_while_war_uncovered(state)
        info["idle_armies"] = idle_info.get("idle_armies") or []
        info["uncovered_sectors"] = [
            {"states": s.get("state_names"), "enemies": s.get("enemies"), "provinces": s.get("province_count"), "status": s.get("status")}
            for s in (idle_info.get("uncovered_sectors") or [])
        ]
        if info["idle_armies"]:
            a0 = info["idle_armies"][0]["army"]
            info["fix"] = {"operation": "military.frontline_options", "parameter": a0, "secondary": 0}
        info["hint"] = (
            "At war with uncovered wartime front sector(s) (0 armies assigned) while idle army(s) have NO frontline! "
            "Query military.frontline_options(<idle_army>, 0) and create frontlines on uncovered wartime sectors BEFORE time.wait."
        )
    elif reason == "LEADER_ALREADY_ASSIGNED":
        op_in = (decision or {}).get("operation")
        sec_in = (decision or {}).get("secondary")
        mil = (state.get("military") or {})
        armies = (mil.get("armies") or {}).get("targets") or []
        groups = (mil.get("army_groups") or {}).get("targets") or []
        ref_map = {a["id"]: f"army #{a.get('index')}" for a in armies if isinstance(a, dict) and a.get("id")}
        ref_map.update({g["id"]: f"army_group #{g.get('index')}" for g in groups if isinstance(g, dict) and g.get("id")})
        conflict = {}
        free_candidates = []
        if op_in == "military.army_leader_assign":
            cands = ((state.get("army_leader_options") or {}).get("candidates") or [])
            picked = next((c for c in cands if isinstance(c, dict) and c.get("index") == sec_in), {})
            pl = (picked.get("leader") if isinstance(picked, dict) else None) or {}
            ref = pl.get("assigned_army_ref") or ""
            conflict = {"index": sec_in, "id": pl.get("id"), "name": pl.get("name"), "currently_commands": ref_map.get(ref, ref)}
            free_candidates = [
                {"index": c.get("index"), "name": (c.get("leader") or {}).get("name"), "rank": (c.get("leader") or {}).get("rank"), "cooldown_status": (c.get("leader") or {}).get("cooldown_status", "no_cooldown"), "is_sick": bool((c.get("leader") or {}).get("sick") or (c.get("leader") or {}).get("is_sick")), "is_wounded": bool((c.get("leader") or {}).get("wounded") or (c.get("leader") or {}).get("is_wounded"))}
                for c in cands
                if isinstance(c, dict) and not ((c.get("leader") or {}).get("assigned_army_ref") or "").strip("0")
            ][:10]
        else:
            cmdrs = (mil.get("commanders") or {}).get("targets") or []
            picked = next((c for c in cmdrs if isinstance(c, dict) and c.get("index") == sec_in), {})
            pl = (picked.get("leader") if isinstance(picked, dict) else None) or {}
            ref = pl.get("assigned_army_ref") or ""
            conflict = {"index": sec_in, "id": pl.get("id"), "name": pl.get("name"), "currently_commands": ref_map.get(ref, ref)}
            free_candidates = [
                {"index": c.get("index"), "name": (c.get("leader") or {}).get("name"), "rank": (c.get("leader") or {}).get("rank"), "rank_code": (c.get("leader") or {}).get("rank_code")}
                for c in cmdrs
                if isinstance(c, dict) and not ((c.get("leader") or {}).get("assigned_army_ref") or "").strip("0") and ((op_in != "military.army_group_leader_assign") or (c.get("leader") or {}).get("rank_code") == 0)
            ][:10]
        info["conflict"] = conflict
        info["free_candidates"] = free_candidates
        info["hint"] = (
            f"Rejected to prevent stripping {conflict.get('currently_commands') or 'another command'}: "
            "reassigning an active commander removes them from their old army/group and triggers HOI4's ~14-day reassignment cooldown! "
            "Pick an unassigned commander from free_candidates (or explicitly unassign first with secondary=0)."
        )
    elif reason == "ARMY_ASSIGN_UNIT_MOVING_CANCEL_FIRST":
        tgt_army = (decision or {}).get("secondary")
        u_id = (decision or {}).get("unit")
        valid_uid = isinstance(u_id, str) and bool(u_id.strip())
        valid_army = type(tgt_army) is int and tgt_army > 0
        mil = (state.get("military") or {}) if isinstance(state, dict) else {}
        u_row = next((u for u in (mil.get("units") or []) if isinstance(u, dict) and u.get("id") == u_id), {}) if valid_uid else {}
        in_combat = bool((u_row.get("combat") or {}).get("memberships")) if isinstance(u_row, dict) else False
        info["hint"] = (
            "The division is moving; HOI4 refuses to regroup moving units. Use military.pull_reserve(parameter=<target_army>, unit=<id>) "
            "to auto-cancel and reassign in ONE step (or call military.cancel(unit=<id>) first; for unassigned divisions use military.army_fill)."
        )
        if valid_uid and not in_combat:
            info["fix"] = (
                {"operation": "military.pull_reserve", "parameter": tgt_army, "secondary": 0, "unit": u_id}
                if valid_army
                else {"operation": "military.cancel", "unit": u_id}
            )
    elif reason == "ARMY_ASSIGN_UNIT_IN_COMBAT":
        u_id = (decision or {}).get("unit")
        mil = (state.get("military") or {})
        u_row = next((u for u in (mil.get("units") or []) if isinstance(u, dict) and u.get("id") == u_id), {})
        is_unassigned = not ((u_row.get("exercise") or {}).get("army") or {}).get("id")
        if is_unassigned and u_id:
            info["hint"] = (
                "The division is currently in combat and cannot change army directly. Either: "
                "(1) call military.order_options(0, 0, unit=<id>) -> military.move to disengage onto a legal_move=true tile FIRST; "
                "(2) if unassigned, organize it standalone via military.army_create(0, 0, unit=<id>); OR "
                "(3) wait until the battle ends."
            )
            info["fix"] = {"operation": "military.army_create", "parameter": 0, "secondary": 0, "unit": u_id}
        else:
            info["hint"] = (
                "The division is in combat and cannot change army directly. Either wait for the battle to end, pick a non-combat "
                "division, or extract it via military.order_options(0, 0, unit=<id>) -> military.move onto a legal_move=true friendly tile."
            )
            if u_id:
                info["fix"] = {"operation": "military.order_options", "parameter": 0, "secondary": 0, "unit": u_id}
    elif reason in ("TIME_WAIT_HOURS_OUT_OF_RANGE_1_720", "TIME_ADVANCE_HOURS_OUT_OF_RANGE_1_24"):
        info["hint"] = "Pass parameter=<hours>: time.wait accepts 1..720, time.advance 1..24. This is a parameter error, not a budget limit."
    elif reason == "EVENT_CHOICE_REQUIRED_BEFORE_WAIT":
        info["pending_events"] = cg.pending_event_choices(state)
        info["hint"] = ("Time cannot run while an event awaits your choice. Choose with events.choose(parameter=<event id>, "
                        "secondary=<option index from the list>). Chains may open a new event; repeat until none remain.")
    return info


def build_rejection_feedback(state, decision, reason, *, max_alternatives=12):
    """Build concise hints and current legal alternatives for a local rejection."""
    guard = _guard_feedback(state, decision, reason) if isinstance(state, dict) else {}
    out = guard if guard else _build_rejection_feedback(state, decision, reason, max_alternatives=max_alternatives)
    if isinstance(state, dict) and isinstance(decision, dict) and decision.get("operation") in ("time.wait", "time.advance"):
        try:
            from episode import collect_blocking_pre_wait_gates
            gates = collect_blocking_pre_wait_gates(state)
            if gates and any(g.get("code") == reason for g in gates):
                out = dict(out) if isinstance(out, dict) else {}
                out["all_blocking_gates"] = gates
                if len(gates) > 1:
                    codes = [g["code"] for g in gates]
                    out["all_blocking_gates_note"] = (
                        f"{len(gates)} blocking gates are currently active ({', '.join(codes)}). "
                        "Resolve ALL of them (e.g. in one hoi4_act_batch) before calling time.wait again."
                    )
        except Exception:
            pass
    return out


def _build_rejection_feedback(state, decision, reason, *, max_alternatives=12):
    """Build concise hints and current legal alternatives for a local rejection."""
    op = decision.get("operation") if isinstance(decision, dict) else None
    snap = state.get("snapshot", {}) if isinstance(state, dict) else {}
    info = {}

    if reason == "DECISION_REVISION_MISMATCH":
        info["hint"] = (
            "Use snapshot action_revision="
            + str(snap.get("action_revision"))
            + " and world="
            + str((snap.get("world") or {}).get("incarnation"))
            + " for all decisions on this turn."
        )
        return info

    if reason == "COUNTRY_CAPITULATED":
        defeated = (state or {}).get("country_defeated") or {}
        info["country_capitulated"] = defeated or True
        info["hint"] = (
            "Player country has capitulated / lost the war; time cannot advance further. "
            "Call hoi4_finish_session(reason='CAPITULATED') or emit {\"turn\": T, \"stop\": \"CAPITULATED\"}."
        )
        return info

    if reason == "UNRESOLVED_SETUP_ALERTS_BLOCK_TIME_WAIT":
        from episode import find_unresolved_pre_wait_alerts

        unresolved = find_unresolved_pre_wait_alerts(state)
        info["unresolved_alerts"] = unresolved
        info["hint"] = (
            f"Cannot advance time while unassigned factories or divisions exist ({', '.join(unresolved)})! "
            "Resolve ALL active alerts first (construction.queue for idle_civ_factories, "
            "production.assign/create for idle_mil_factories, military.army_create_all/army_assign "
            "for unassigned_divisions), then call time.wait."
        )
        alts = {}
        if "idle_civ_factories" in unresolved:
            con = (state or {}).get("construction") or {}
            queued = {(q.get("location"), q.get("type")) for q in (con.get("queue") or []) if isinstance(q, dict)}
            civ_t, mil_t = con.get("civilian_type"), con.get("military_type")
            alts["construction"] = {
                "civ_free": con.get("available_civilian_factories"),
                "civilian_type": civ_t,
                "military_type": mil_t,
                "locations": [
                    {"id": loc.get("id"), "can_civ": loc.get("can_queue_civilian"), "can_mil": loc.get("can_queue_military")}
                    for loc in (con.get("locations") or [])
                    if isinstance(loc, dict) and (
                        (loc.get("can_queue_civilian") and (loc.get("id"), civ_t) not in queued)
                        or (loc.get("can_queue_military") and (loc.get("id"), mil_t) not in queued)
                    )
                ][:max_alternatives],
            }
        if "idle_mil_factories" in unresolved:
            prod = (state or {}).get("production") or {}
            alts["production"] = {
                "mil_free": prod.get("available_military_factories"),
                "lines": [
                    {"line": ln.get("line"), "equipment": ln.get("equipment"), "req": ln.get("requested_factories")}
                    for ln in (prod.get("lines") or [])
                    if isinstance(ln, dict)
                    and isinstance(ln.get("requested_factories"), int)
                    and ln["requested_factories"] < hoi4_defines.max_mil_factories_per_line(state, line=ln)
                ][:max_alternatives],
                "creatable_equipment": [
                    {"equipment": c.get("equipment"), "name": c.get("name")}
                    for c in (prod.get("equipment_choices") or [])
                    if isinstance(c, dict) and c.get("military_line_supported") and not c.get("already_producing")
                ][:max_alternatives],
            }
        if "unassigned_divisions" in unresolved:
            mil = (state or {}).get("military") or {}
            armies = ((mil.get("armies") or {}).get("targets") or [])
            alts["military"] = {
                "unassigned_unit_count": mil.get("unassigned_unit_count"),
                "armies": [{"index": a.get("index"), "id": a.get("id")} for a in armies[:max_alternatives] if isinstance(a, dict)],
                "unassigned_units": [
                    u.get("id") for u in (mil.get("units") or [])
                    if isinstance(u, dict) and not ((u.get("exercise") or {}).get("army") or {}).get("id")
                ][:max_alternatives],
            }
        info["legal_alternatives"] = alts
        return info

    if reason == "PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE":
        import plan_guard

        tag = plan_guard.country_tag_for_id(state, decision.get("parameter"))
        cur = (((state or {}).get("strategic_plan") or {}).get("current_plan") or {})
        war_plan = cur.get("war_plan") or []
        matching = [w for w in war_plan if isinstance(w, dict) and w.get("target_tag") == tag]
        if op == "diplomacy.justify_state" and matching and any(w.get("casus_belli") == "focus" for w in matching):
            focus_keys = [w.get("focus_key") for w in matching if w.get("focus_key")]
            info["hint"] = (
                f"{tag} is ALREADY in your strategic war_plan with casus_belli='focus' (focus_key={focus_keys}). "
                "You do NOT need to spend PP on manual diplomacy.justify_state — execute your focus_roadmap instead! "
                "If you deliberately want to switch to manual justification, update hoi4_plan(war_plan=[...]) to casus_belli='justify' first."
            )
        else:
            info["hint"] = (
                f"{op} toward {tag or decision.get('parameter')} is not in your strategic war_plan. War is a plan-level decision: "
                "first call hoi4_plan(war_plan=[{target_tag, casus_belli: 'focus'|'justify'|'existing'|'defensive', "
                "expected_enemies: [tags of guarantors/allies likely to join], focus_key (if casus_belli='focus'), rationale}], "
                "diplomacy_and_war_plan=...) explaining WHY this war, WHY now, and WHO will join against you. "
                "Prefer focus-granted wargoals over manual justification. justify_state needs casus_belli='justify'."
            )
        info["legal_alternatives"] = {
            "target_tag": tag,
            "current_war_plan": war_plan,
            "known_unknowns": ["guarantees", "factions", "world_tension"],
        }
        return info

    if reason == "UNASSIGNED_COMMANDER_BLOCKS_TIME_WAIT":
        from episode import find_unassigned_commander_blockers

        blockers = find_unassigned_commander_blockers(state)
        info.update(blockers)
        info["hint"] = (
            "Cannot advance time while staffed armies or army groups have no commander and an idle/promotable/recruitable "
            "leader is available! Shortcut: call hoi4_macro(macro='organize_command_hierarchy') (supports dry_run=true) "
            "to auto-assign free non-cooldown/non-sick Marshal & Generals, or manually run military.army_leader_options "
            "+ military.army_leader_assign / military.army_group_leader_assign / military.leader_recruit(1, 0)."
        )
        return info

    if reason == "PEACE_REQUIRED" or reason.startswith("PEACE_"):
        peace = (((state or {}).get("politics") or {}).get("peace") or {})
        loc_entries = (((state or {}).get("localization") or {}).get("entries") or {})
        raw_opts = [o for o in (peace.get("options") or []) if isinstance(o, dict)]
        score_avail = peace.get("score_available")
        selectable_opts = []
        for o in raw_opts:
            if o.get("type") != "take_state":
                continue
            if o.get("selectable") is False or o.get("already_selected") is True:
                continue
            sid = o.get("state_id")
            tc = o.get("target_country")
            price = o.get("price")
            sname = o.get("state_name") or (loc_entries.get(f"STATE_{sid}") if isinstance(sid, int) else None)
            entry = {
                "operation": "peace.select_take_state",
                "parameter": tc,
                "secondary": sid,
                **({"state_name": sname} if sname else {}),
                **({"price": price} if price is not None else {}),
                **(
                    {"affordable": bool(isinstance(price, int) and isinstance(score_avail, int) and 0 <= price <= score_avail)}
                    if price is not None and score_avail is not None
                    else {}
                ),
            }
            selectable_opts.append(entry)
        info["peace_state"] = {
            "pending": bool(peace.get("pending")),
            "round": peace.get("round"),
            "score_available": score_avail if score_avail is not None else peace.get("score"),
            "can_submit": peace.get("can_submit"),
            "can_done": peace.get("can_done"),
            "options_count": len(raw_opts),
            "sample_options": raw_opts[:8],
        }
        info["legal_alternatives"] = {
            "can_submit": peace.get("can_submit"),
            "can_done": peace.get("can_done"),
            "score_available": score_avail,
            "take_state_calls": selectable_opts[:max_alternatives],
        }
        if selectable_opts:
            first_aff = next((x for x in selectable_opts if x.get("affordable") is not False), selectable_opts[0])
            info["fix"] = {
                "operation": "peace.select_take_state",
                "parameter": first_aff["parameter"],
                "secondary": first_aff["secondary"],
            }
        elif peace.get("can_submit") is True:
            info["fix"] = {"operation": "peace.submit", "parameter": 0, "secondary": 0}
        elif peace.get("can_done") is True:
            info["fix"] = {"operation": "peace.done", "parameter": 0, "secondary": 0}
        info["hint"] = (
            "Peace conference requires action before resuming time! "
            "IMPORTANT parameter order: peace.select_take_state(parameter=<target_country_id_or_tag>, secondary=<state_id_or_name>) "
            "(NOT option_index, and NOT (state_id, 0)). "
            "Select desired states (see legal_alternatives.take_state_calls), then call peace.submit(0, 0), "
            "and exit when finished via peace.done(0, 0)."
        )
        return info

    if reason == "LEADER_RECRUIT_NOT_ELIGIBLE":
        mil = (state or {}).get("military") or {}
        cmdrs = mil.get("commanders") or {}
        info["hint"] = (
            "military.leader_recruit requires parameter=1 (General) or 2 (Admiral), secondary=0, no unit field, "
            "and sufficient Command Power (`can_recruit_general=true` or `can_recruit_admiral=true`)."
        )
        info["legal_alternatives"] = {
            "command_power": mil.get("command_power"),
            "can_recruit_general": cmdrs.get("can_recruit_general"),
            "recruit_general_cp_cost": cmdrs.get("recruit_general_cp_cost"),
            "can_recruit_admiral": cmdrs.get("can_recruit_admiral"),
            "recruit_admiral_cp_cost": cmdrs.get("recruit_admiral_cp_cost"),
        }
        return info

    if reason == "ARMY_CREATE_ALL_BLOCKED_FREE_SLOTS_EXIST":
        mil = (state or {}).get("military") or {}
        info["hint"] = (
            "Existing armies already have enough free command slots for unassigned divisions! "
            "Do NOT spam military.army_create_all (which creates tiny splinter armies without generals); "
            "use military.army_fill or military.army_assign(0, army_idx, unit=<id>) to reinforce existing armies."
        )
        info["legal_alternatives"] = {
            "unassigned_unit_count": mil.get("unassigned_unit_count"),
            "armies": [
                {"index": a.get("index"), "id": a.get("id"), "members": len(a.get("members") or []), "can_receive_unit": a.get("can_receive_unit", a.get("eligible"))}
                for a in ((mil.get("armies") or {}).get("targets") or [])[:max_alternatives]
                if isinstance(a, dict)
            ],
        }
        return info

    if reason == "PREWAR_BORDER_DEPLOYMENT_REQUIRED":
        import plan_guard

        unready = plan_guard.find_unready_prewar_borders(state)
        info["unready_borders"] = unready
        info["hint"] = (
            "Planned war is within 30 days, but a land border with the war target (or expected enemy) has NO staffed "
            "army frontline! Inspect frontline_options via military.frontline_options(army_idx, 0) (or hoi4_inspect_domain('military', 'borders:<TAG>')) "
            "and create/staff a frontline along that border BEFORE advancing time."
        )
        return info

    if reason == "PLAN_DEVIATION_FOCUS_ROUTE_CHANGE":
        import plan_guard

        conflict = plan_guard.focus_route_conflict(state, decision.get("parameter")) or {}
        info["hint"] = (
            f"Selecting {conflict.get('selected_focus')} abandons planned roadmap focus "
            f"{conflict.get('abandons_roadmap_focus')} (mutually exclusive via {conflict.get('via_exclusive_focus')}). "
            "This is a full national-focus route change: if deliberate, update hoi4_plan(focus_roadmap=[...], overall_strategy=...) "
            "with the new route and reason first; otherwise pick a focus on your current roadmap."
        )
        info["legal_alternatives"] = {
            "route_conflict": conflict,
            "roadmap_next": [
                c.get("focus") for c in (((state or {}).get("focus") or {}).get("candidates") or [])
                if isinstance(c, dict) and c.get("selectable_now") and c.get("name") in set(plan_guard.roadmap_keys(state))
            ][:max_alternatives],
        }
        return info

    if reason == "BRIEFING_UNREAD_BLOCKS_TIME_WAIT":
        brief = (((state or {}).get("strategic_plan") or {}).get("briefing") or {})
        info["hint"] = (
            f"A new half-month global briefing ({brief.get('last_period')}) is unread. "
            "Call hoi4_briefing(section='summary') (changes + plan check + risks, ~2 KB) before advancing time."
        )
        return info

    if reason == "WAR_DECLARATION_WITHOUT_FRONTLINE":
        opts = (state or {}).get("declaration_options") or {}
        borders = ((opts.get("frontier") or {}).get("borders") or [])
        border_own = sorted({b.get("own_province") for b in borders if isinstance(b, dict) and isinstance(b.get("own_province"), int)})
        armies = (((state or {}).get("military") or {}).get("armies") or {}).get("targets") or []
        info["hint"] = (
            f"Cannot declare war while ZERO armies have a frontline on your shared land border with target "
            f"country_id={decision.get('parameter')} ({len(borders)} border edges)! "
            "Draw army frontline(s) onto this border FIRST via military.frontline_options(army_index, 0) -> "
            "military.frontline_create(army_index, option_index), then re-query diplomacy.declaration_options and declare_war."
        )
        info["legal_alternatives"] = {
            "target_country_id": decision.get("parameter"),
            "border_edge_count": len(borders),
            "border_own_provinces": border_own[:max_alternatives],
            "armies": [
                {"index": a.get("index"), "members": len(a.get("members") or []), "has_frontline": bool((a.get("frontline_roots") or {}).get("orders"))}
                for a in armies[:max_alternatives] if isinstance(a, dict)
            ],
        }
        return info

    if reason == "OFFENSIVE_TARGET_NOT_AT_WAR":
        off_opts = ((state or {}).get("offensive_options") or {}).get("options") or []
        wartime = [
            {
                "index": o.get("index"),
                "province": o.get("province"),
                "controller": o.get("controller"),
                "state_name": (o.get("public_context") or {}).get("state_name"),
            }
            for o in off_opts
            if isinstance(o, dict) and o.get("at_war_with_controller") is True
        ]
        if wartime:
            info["hint"] = (
                "Selected offensive target province belongs to a neutral/non-war country (at_war_with_controller=false)! "
                "Pick an option index from wartime_options where at_war_with_controller=true."
            )
        else:
            info["hint"] = (
                "This army's frontline only borders a neutral/non-war country (0 wartime offensive targets)! "
                "Do NOT create or enable an offensive against a neutral neighbor: delete this neutral frontline via "
                "military.frontline_delete(army_index, root_order_id), redraw onto a war opponent via "
                "military.frontline_options -> military.frontline_create, or use military.order_options + military.attack."
            )
        info["legal_alternatives"] = {"wartime_options": wartime[:max_alternatives]}
        return info

    if reason == "CANCEL_NOT_CURRENTLY_LEGAL":
        info["hint"] = "Selected unit has no cancellable movement/retreat order right now; pick a unit with an active order or choose another operation."
        units = (state.get("military") or {}).get("units") or []
        cancellable = [u.get("id") for u in units if (u.get("cancel") or {}).get("legal") is True]
        if cancellable:
            info["legal_alternatives"] = cancellable[:max_alternatives]
        return info

    if reason == "ACTION_BLOCKED_BY_CAPABILITY_GATE":
        actions_cap = (snap.get("capabilities") or {}).get("actions") or {}
        cap_reason = actions_cap.get("reason") or "CAPABILITY_LOCKED"
        cap_allowed = actions_cap.get("allowed") or []
        ev_rows = (state.get("events") or {}).get("events") or []
        info["capability_reason"] = cap_reason
        if cap_reason == "EVENT_CHOICE_ONLY" or ev_rows:
            info["hint"] = (
                f"All normal actions (including '{op}') are temporarily locked ({cap_reason}) while a pending event "
                "requires a choice! Resolve pending event(s) FIRST via events.choose(parameter=event_id, secondary=option_index), "
                f"then retry '{op}' on the updated action_revision."
            )
        else:
            info["hint"] = (
                f"Operation '{op}' is currently unavailable under capability state '{cap_reason}'. "
                "Choose an operation from allowed_operations."
            )
        info["legal_alternatives"] = {
            "allowed_operations": cap_allowed[:max_alternatives],
            "pending_events": [
                {
                    "event_id": e.get("id"),
                    "title": e.get("title"),
                    "options": [o.get("index") for o in (e.get("options") or []) if o.get("can_select")],
                }
                for e in ev_rows[:max_alternatives]
                if isinstance(e, dict)
            ],
        }
        return info

    if reason == "WAR_TARGET_NOT_CURRENT_PUBLIC_CATALOG":
        targets = ((state.get("politics") or {}).get("diplomacy") or {}).get("targets") or []
        info["hint"] = (
            "Pass parameter=<country_id> from politics.diplomacy.targets (use hoi4_inspect_domain('politics', 'targets') "
            "to look up tag -> country_id) and secondary=0."
        )
        info["legal_alternatives"] = [
            {"tag": t.get("tag"), "country_id": t.get("country_id"), "at_war": t.get("at_war")}
            for t in targets[:max_alternatives]
            if isinstance(t, dict)
        ]
        return info

    if reason == "EVENT_CHOICE_NOT_AVAILABLE":
        ev_rows = (state.get("events") or {}).get("events") or []
        info["hint"] = "Provide an active event id (parameter) and selectable option index (secondary)."
        info["legal_alternatives"] = [
            {"event_id": e.get("id"), "options": [o.get("index") for o in e.get("options", []) if o.get("can_select")]}
            for e in ev_rows[:max_alternatives]
        ]
        return info

    if reason == "POPUP_NOT_FOUND_OR_UNAVAILABLE":
        popups = (state.get("events") or {}).get("popups") or []
        seen_pids = set()
        unique_popups = []
        for p in popups:
            if isinstance(p, dict) and p.get("id") and p.get("id") not in seen_pids:
                seen_pids.add(p.get("id"))
                unique_popups.append({"id": p.get("id"), "kind": p.get("kind"), "title": p.get("title")})
        info["hint"] = (
            "Popup was already dismissed or does not exist; pass a distinct active popup id from "
            "alerts.pending_popups as parameter (dismiss each unique popup id at most once), with secondary=0."
        )
        info["legal_alternatives"] = unique_popups[:max_alternatives]
        return info

    if reason == "FOCUS_NOT_CURRENTLY_SELECTABLE":
        focus = state.get("focus") or {}
        current = focus.get("current")
        cands = [
            {"focus": c.get("focus"), "name": c.get("name"), "selectable_now": c.get("selectable_now")}
            for c in (focus.get("candidates") or [])
            if isinstance(c, dict) and c.get("selectable_now") is True
        ]
        if current is not None:
            info["hint"] = (
                f"Focus '{current.get('name') or current.get('focus')}' is already in progress; "
                "do NOT call focus.select until it completes."
            )
        else:
            info["hint"] = "Pick a focus id from domains.focus.candidates with selectable_now=true and secondary=0."
        info["legal_alternatives"] = cands[:max_alternatives]
        return info

    if reason == "RESEARCH_SCREEN_NOT_OPEN_OR_UNAVAILABLE":
        res = state.get("research") or {}
        info["hint"] = (
            "Call research.close_screen(0, 0) only while domains.research.tech_screen_open=true "
            "and close_screen_available=true (and only while paused in singleplayer)."
        )
        info["legal_alternatives"] = {
            "tech_screen_open": bool(res.get("tech_screen_open")),
            "close_screen_available": bool(res.get("close_screen_available")),
        }
        return info

    if reason == "ADVISOR_NOT_CURRENTLY_APPOINTABLE":
        cands = ((state.get("politics") or {}).get("advisors") or {}).get("candidates") or []
        info["hint"] = "Choose an advisor id with can_appoint=true and installed=false."
        info["legal_alternatives"] = [
            {"id": c.get("id"), "name": c.get("name")}
            for c in cands if c.get("can_appoint") is True and c.get("installed") is False
        ][:max_alternatives]
        return info

    if reason in ("DECISION_NOT_CURRENT_VISIBLE_CATALOG", "DECISION_DESCRIPTION_REQUIRED_OR_STALE_OR_INELIGIBLE"):
        decs = ((state.get("politics") or {}).get("decisions") or {}).get("decisions") or []
        info["hint"] = (
            "Call decisions.describe (parameter=<id>, secondary=0) on the current action_revision "
            "immediately before decisions.select; decisions.select can only run standalone or at batch index 0."
        )
        info["legal_alternatives"] = [
            {"id": d.get("id"), "key": d.get("key")}
            for d in decs if d.get("normal_select_supported") and d.get("can_select")
        ][:max_alternatives]
        return info

    if reason == "INVALID_LAW_SELECTION":
        laws = (state.get("politics") or {}).get("laws") or []
        info["hint"] = "Pick a law id with can_select=true and installed=false."
        info["legal_alternatives"] = [
            {"id": law.get("id"), "name": law.get("name"), "group": law.get("group")}
            for law in laws if law.get("can_select") and not law.get("installed")
        ][:max_alternatives]
        return info

    if reason == "IDEA_NOT_CURRENTLY_SELECTABLE":
        ideas = (state.get("politics") or {}).get("ideas") or []
        info["hint"] = (
            "Pick an idea id from politics.ideas with can_select=true and installed=false (secondary=0) for concerns/designers/spirits; "
            "for political/military advisors in politics.advisors.candidates, use politics.appoint_advisor instead of politics.select_idea."
        )
        info["legal_alternatives"] = [
            {"id": x.get("id"), "key": x.get("key"), "category": x.get("category"), "cost": x.get("cost"), "currency": x.get("currency")}
            for x in ideas if isinstance(x, dict) and x.get("can_select") and not x.get("installed")
        ][:max_alternatives]
        return info

    if reason == "IDEA_REPLACEMENT_NOT_ELIGIBLE":
        ideas = (state.get("politics") or {}).get("ideas") or []
        info["hint"] = "Pick parameter=installed_idea_id and secondary=same_group_available_allowed_idea_id."
        info["legal_alternatives"] = [
            {"id": x.get("id"), "key": x.get("key"), "group": x.get("group"), "installed": bool(x.get("installed"))}
            for x in ideas if isinstance(x, dict) and (x.get("installed") or (x.get("allowed") and x.get("available")))
        ][:max_alternatives]
        return info

    if reason == "GRAND_DOCTRINE_NOT_UNLOCKABLE":
        doc = (state.get("politics") or {}).get("doctrines") or {}
        info["hint"] = "Pick a grand_candidates[].id with can_unlock=true as parameter, with secondary=0."
        info["legal_alternatives"] = [
            {"id": x.get("id"), "key": x.get("key"), "cost": x.get("cost"), "xp_type": x.get("xp_type")}
            for x in (doc.get("grand_candidates") or []) if isinstance(x, dict) and x.get("can_unlock")
        ][:max_alternatives]
        return info

    if reason == "SUB_DOCTRINE_NOT_UNLOCKABLE":
        doc = (state.get("politics") or {}).get("doctrines") or {}
        info["hint"] = "Pick a sub_candidates[].action_id with can_unlock=true as parameter, with secondary=0."
        info["legal_alternatives"] = [
            {"action_id": x.get("action_id"), "key": x.get("key"), "slot": x.get("slot"), "cost": x.get("cost"), "xp_type": x.get("xp_type")}
            for x in (doc.get("sub_candidates") or []) if isinstance(x, dict) and x.get("can_unlock")
        ][:max_alternatives]
        return info

    if reason == "PRODUCTION_MIO_NOT_ELIGIBLE":
        prod = state.get("production") or {}
        info["hint"] = "Pick parameter=<line> with mio_change_allowed=true and secondary=<unlocked_mio.id> with has_capacity=true."
        info["legal_alternatives"] = {
            "lines": [
                {"line": l.get("line"), "equipment": l.get("equipment"), "mio_key": l.get("mio_key"), "mio_change_allowed": l.get("mio_change_allowed")}
                for l in (prod.get("lines") or [])[:max_alternatives]
            ],
            "mios": [
                {"id": m.get("id"), "key": m.get("key"), "unlocked": m.get("unlocked"), "has_capacity": m.get("has_capacity")}
                for m in (prod.get("mios") or []) if isinstance(m, dict) and m.get("unlocked") and m.get("has_capacity")
            ][:max_alternatives],
        }
        return info

    if reason == "TEMPLATE_UPDATE_NOT_ELIGIBLE":
        tr = (state.get("military") or {}).get("training") or {}
        scale = tr.get("army_xp_scale") or 100000
        try:
            army_xp = round(int(tr.get("army_xp_raw") or 0) / scale, 1)
        except (TypeError, ValueError):
            army_xp = None
        info["hint"] = (
            "Pack parameter=(template_index<<16)|(grid_kind<<12)|(x<<4)|y "
            "(grid_kind 0=regiments 5x5, 1=support 1x5) and secondary=0 (clear) or unlocked sub_unit_catalog[].id matching grid_kind and column category."
        )
        info["legal_alternatives"] = {
            "army_xp": army_xp,
            "templates": [
                {
                    "index": t.get("index"),
                    "name": t.get("name"),
                    "regiments_count": len(((t.get("composition") or {}).get("regiments") or {}).get("cells") or []),
                    "support_count": len(((t.get("composition") or {}).get("support") or {}).get("cells") or []),
                }
                for t in (tr.get("templates") or [])[:max_alternatives]
                if isinstance(t, dict)
            ],
            "sub_units": [
                {"id": s.get("id"), "key": s.get("key"), "is_support": s.get("is_support"), "category": s.get("category")}
                for s in (tr.get("sub_unit_catalog") or [])
                if isinstance(s, dict) and s.get("can_design") and s.get("unlocked") and s.get("can_train")
            ][:max_alternatives * 2],
        }
        return info

    if reason in (
        "ORDER_TARGET_NOT_NATIVE_ELIGIBLE",
        "ORDER_OPTIONS_CURRENT_OWN_UNIT_REQUIRED",
        "ORDER_OPTIONS_REQUIRED_OR_STALE_OR_WRONG_UNIT",
    ):
        quote = state.get("ordinary_order_options") or {}
        quoted_unit = quote.get("unit") if isinstance(quote, dict) else None
        opts = (quote.get("options") or []) if isinstance(quote, dict) else []
        key = "legal_attack" if op == "military.attack" else "legal_move"
        targets = [o.get("target") for o in opts if isinstance(o, dict) and o.get(key) is True][:max_alternatives]
        if reason == "ORDER_OPTIONS_REQUIRED_OR_STALE_OR_WRONG_UNIT" and quoted_unit:
            info["hint"] = (
                f"ordinary_order_options holds ONLY ONE unit quote at a time (currently quoted_unit={quoted_unit}, "
                f"not {decision.get('unit')}); execute military.attack/move for {quoted_unit} first, or re-query "
                f"military.order_options(0, 0, unit='{decision.get('unit')}') right before attacking."
            )
            info["legal_alternatives"] = {"quoted_unit": quoted_unit, "targets": targets}
        else:
            info["hint"] = "Query military.order_options for the target unit first or select an eligible adjacent target from ordinary_order_options."
            info["legal_alternatives"] = targets
        return info

    if reason in ("UNIT_ID_REQUIRED", "FULL_UNIT_ID_REQUIRED"):
        info["hint"] = (
            "Pass a 16-hex lowercase unit='<id>' copied from domains.military.units "
            "or military.attack_hints / bot_advice.attack_targets."
        )
        units = (state.get("military") or {}).get("units") or []
        info["legal_alternatives"] = [u.get("id") for u in units if u.get("id")][:max_alternatives]
        return info

    if reason == "TRAINING_TEMPLATE_OR_PROVINCE_NOT_AVAILABLE":
        tmps = ((state.get("military") or {}).get("training") or {}).get("templates") or []
        info["hint"] = "Pick a training template index with native_queue_condition=true and a valid own deployment province (1..100000)."
        info["legal_alternatives"] = [
            {"index": t.get("index"), "name": t.get("name")}
            for t in tmps if t.get("native_queue_condition")
        ][:max_alternatives]
        return info

    if reason == "DEPLOYMENT_LINE_NOT_NATIVE_ELIGIBLE":
        queue = ((state.get("military") or {}).get("training") or {}).get("queue") or []
        info["hint"] = "Specify group index (parameter) and line index (secondary) where native_deploy_allowed=true."
        alts = []
        for g in queue:
            for ln in g.get("lines") or []:
                if ln.get("deploy_check_available") and ln.get("native_deploy_allowed"):
                    alts.append({"group": g.get("index"), "line": ln.get("index")})
        info["legal_alternatives"] = alts[:max_alternatives]
        return info

    if reason == "SUPPLY_MOTOR_CURRENT_OWN_NODE_REQUIRED":
        nodes = ((state.get("military") or {}).get("supply_nodes") or {}).get("nodes") or []
        info["hint"] = "Pick an own supply node province with can_set_motorization=true and a target level (0, 1, or 2) different from current."
        info["legal_alternatives"] = [
            {"province": n.get("province"), "motor": n.get("motorization_level")}
            for n in nodes if n.get("can_set_motorization")
        ][:max_alternatives]
        return info

    if reason in (
        "TRADE_QUOTE_NOT_CURRENT_OR_INVALID_UNITS",
        "TRADE_MODIFICATION_NOT_AVAILABLE",
        "TRADE_CONTRACT_NOT_CURRENT",
        "TRADE_CANCEL_NOT_AVAILABLE",
    ):
        trade = (state.get("production") or {}).get("trade") or {}
        if reason == "TRADE_QUOTE_NOT_CURRENT_OR_INVALID_UNITS":
            info["hint"] = "Choose an offer id from trade.offers and units matching unit_step (or maximum_units)."
            info["legal_alternatives"] = [
                {k: o.get(k) for k in ("id", "resource", "seller_tag", "unit_step", "maximum_units") if k in o}
                for o in (trade.get("offers") or [])[:max_alternatives]
            ]
        else:
            info["hint"] = "Choose a current contract id from trade.contracts matching cancel_available/modify_available."
            info["legal_alternatives"] = [
                {k: c.get(k) for k in ("id", "resource", "seller_tag", "cancel_available", "modify_available", "unit_step", "maximum_units") if k in c}
                for c in (trade.get("contracts") or [])[:max_alternatives]
            ]
        return info

    if reason in (
        "AIR_REGION_OPTIONS_REQUIRED_OR_STALE",
        "AIR_TRAINING_WING_NOT_ELIGIBLE",
        "AIR_METHOD_OR_WING_UNAVAILABLE",
        "AIR_MISSION_NOT_ELIGIBLE",
        "AIR_OPTIONS_NO_SECONDARY",
    ):
        wings = ((state.get("military") or {}).get("air") or {}).get("wings") or []
        info["hint"] = "Query air.region_options first on the same action_revision before air.assign_region, and pass a wing unit id from military.air.wings."
        info["legal_alternatives"] = [
            {"id": w.get("id"), "region": w.get("assigned_region"), "can_train_start": w.get("can_start_training")}
            for w in wings[:max_alternatives]
        ]
        return info

    if reason in (
        "NAVY_REGION_OPTIONS_REQUIRED_OR_STALE",
        "NAVY_METHOD_UNAVAILABLE",
        "NAVY_TASK_FORCE_NOT_ELIGIBLE",
        "NAVY_HOME_RETURN_NOT_ELIGIBLE",
        "NAVY_FLEET_REQUIRED",
        "NAVY_OPTIONS_NO_SECONDARY",
    ):
        fleets = ((state.get("military") or {}).get("navy") or {}).get("fleets") or []
        info["hint"] = "Query navy.fleet_region_options with unit=<fleet_id> before navy.add_fleet_region, or pass unit=<task_force_id> for mission/return_home."
        info["legal_alternatives"] = [
            {"fleet_id": f.get("id"), "task_forces": [t.get("id") for t in (f.get("task_forces") or [])]}
            for f in fleets[:max_alternatives]
        ]
        return info

    if reason in ("FRONTLINE_CREATE_NOT_ALLOWED", "FRONTLINE_OPTIONS_REQUIRED_OR_STALE"):
        targets = ((state.get("military") or {}).get("armies") or {}).get("targets") or []
        opts = state.get("frontline_options") or {}
        army_idx = (decision or {}).get("parameter")
        army_row = next((t for t in targets if t.get("index") == army_idx), None)
        roots = [r.get("id") for r in ((army_row or {}).get("frontline_roots") or {}).get("orders", [])]
        trn = (army_row or {}).get("training") or {}
        if reason == "FRONTLINE_CREATE_NOT_ALLOWED" or (opts.get("can_create") is False and (roots or trn.get("enabled") or trn.get("until_trained"))):
            if trn.get("enabled") or trn.get("until_trained"):
                info["hint"] = (
                    f"Army {army_idx} is currently exercising (training.enabled=true), which blocks frontline creation (can_create=false). "
                    f"Stop exercising via military.army_training({army_idx}, 0) first, then query military.frontline_options({army_idx}, 0) -> frontline_create."
                )
            elif roots:
                info["hint"] = (
                    f"Army {army_idx} already has frontline order(s) {roots} so frontline_options.can_create=false. "
                    f"Do NOT re-query frontline_options; call military.frontline_delete({army_idx}, root_order_id) first "
                    "to replace it, OR create a separate army via military.army_create."
                )
            else:
                info["hint"] = (
                    f"Army {army_idx} currently has frontline_options.can_create=false "
                    f"(all_members_owned_flat={trn.get('all_members_owned_flat')}, training.enabled={trn.get('enabled')}, "
                    f"orders_count={len(((army_row or {}).get('battle_plan_tree') or {}).get('orders') or [])}). "
                    "If all_members_owned_flat=false, foreign/expeditionary divisions in this army block frontlines: "
                    "separate them or create a clean army via military.army_create."
                )
            info["legal_alternatives"] = [
                {
                    "index": t.get("index"),
                    "id": t.get("id"),
                    "members": len(t.get("members") or []),
                    "all_members_owned_flat": (t.get("training") or {}).get("all_members_owned_flat"),
                    "orders_count": len((t.get("battle_plan_tree") or {}).get("orders") or []),
                    "training_enabled": bool((t.get("training") or {}).get("enabled")),
                    "existing_frontline_roots": [r.get("id") for r in (t.get("frontline_roots") or {}).get("orders", [])],
                }
                for t in targets[:max_alternatives]
            ]
            return info

    if reason == "ARMY_LEADER_CURRENT_TARGET_REQUIRED":
        targets = ((state.get("military") or {}).get("armies") or {}).get("targets") or []
        assignable = [
            t.get("index") for t in targets
            if (t.get("training") or {}).get("all_members_owned_flat", t.get("eligible")) is True
        ]
        if assignable:
            info["hint"] = (
                f"Pick an army index where all_members_owned_flat=true from {assignable}, query "
                f"military.army_leader_options({assignable[0]}, 0) on the current action_revision, "
                "then run military.army_leader_assign standalone. "
                "Note: eligible=false only reflects frontline orders/training and does NOT block commander assignment."
            )
        else:
            info["hint"] = (
                "No assignable owned flat army found (all_members_owned_flat must be true); "
                "skip army leader assignment (or create/populate an army via military.army_create_all / "
                "military.army_assign) and do NOT retry army_leader_options/assign."
            )
        info["legal_alternatives"] = [
            {
                "index": t.get("index"),
                "id": t.get("id"),
                "all_members_owned_flat": (t.get("training") or {}).get("all_members_owned_flat", t.get("eligible")),
                "eligible": t.get("eligible"),
                "orders_count": t.get("orders_count", len((t.get("battle_plan_tree") or {}).get("orders") or [])),
            }
            for t in targets[:max_alternatives]
        ]
        return info

    if reason == "ARMY_ORG_CURRENT_TARGET_REQUIRED":
        mil = state.get("military") or {}
        targets = (mil.get("armies") or {}).get("targets") or []
        groups = (mil.get("army_groups") or {}).get("targets") or []
        cmdrs = (mil.get("commanders") or {}).get("targets") or []
        info["hint"] = (
            "Use military.army_create_all(0, 0) when unassigned_unit_count>0; "
            "military.army_split_half(army_index, 0) for flat armies with >=2 divisions; "
            "military.leader_promote(commander_index, 0) when rank_code==1 and can_promote==true (CP>=40); "
            "military.army_group_create(army_index, 0) for ungrouped flat armies; "
            "military.army_group_assign(army_index, group_index) (group_index=0 detaches from army group); "
            "military.army_group_leader_assign(group_index, fm_index) for rank_code==0 Field Marshals (0=unassign)."
        )
        info["legal_alternatives"] = {
            "unassigned_unit_count": mil.get("unassigned_unit_count"),
            "command_power": mil.get("command_power"),
            "armies": [
                {
                    "index": t.get("index"),
                    "members": t.get("member_count") or len(t.get("members") or []),
                    "all_flat": (t.get("training") or {}).get("all_members_owned_flat"),
                    "parent_army_group_index": t.get("parent_army_group_index", 0),
                }
                for t in targets[:max_alternatives]
            ],
            "army_groups": [
                {"index": g.get("index"), "leader_ref": g.get("leader_ref"), "army_indices": g.get("army_indices") or []}
                for g in groups[:max_alternatives]
            ],
            "commanders": [
                {
                    "index": c.get("index"),
                    "name": (c.get("leader") or {}).get("name"),
                    "rank": (c.get("leader") or {}).get("rank"),
                    "rank_code": (c.get("leader") or {}).get("rank_code"),
                    "max_divisions": (c.get("leader") or {}).get("max_divisions"),
                    "can_promote": (c.get("leader") or {}).get("can_promote"),
                }
                for c in cmdrs[:max_alternatives]
                if isinstance(c, dict)
            ],
        }
        return info

    if reason in (
        "FRONTLINE_CURRENT_ARMY_REQUIRED",
        "FRONTLINE_OPTIONS_NO_CHOICE",
        "FRONTLINE_OPTIONS_REQUIRED_OR_STALE",
        "FRONTLINE_ORDER_NOT_CURRENT_OWN_ROOT",
        "OFFENSIVE_OPTIONS_REQUIRED_OR_STALE",
        "OFFENSIVE_SELECTED_CURRENT_ARMY_REQUIRED",
        "OFFENSIVE_DELETE_STOPPED_GROUP_REQUIRED",
        "PLAN_CURRENT_OWN_ROOT_STATE_REQUIRED",
        "ARMY_LEADER_OPTIONS_NO_CHOICE",
        "ARMY_LEADER_OPTIONS_REQUIRED_OR_STALE",
    ):
        targets = ((state.get("military") or {}).get("armies") or {}).get("targets") or []
        info["hint"] = (
            "Query the corresponding *_options operation immediately beforehand on the current action_revision "
            "and place the creation/assignment action standalone or at batch index 0."
        )
        info["legal_alternatives"] = [
            {"index": t.get("index"), "id": t.get("id"), "eligible": t.get("eligible")}
            for t in targets[:max_alternatives]
        ]
        return info

    if reason == "WAR_JUSTIFICATION_OPTIONS_REQUIRED_OR_STALE_OR_INELIGIBLE":
        return _war_justification_feedback(info, state, decision, max_alternatives)

    if reason == "DECLARATION_QUOTE_REQUIRED_OR_STALE_OR_INELIGIBLE":
        return _declaration_feedback(info, state, decision, max_alternatives)

    if reason in (
        "RESEARCH_START_INVALID",
        "RESEARCH_START_SLOT_OR_TECH_INELIGIBLE",
        "RESEARCH_START_CANDIDATE_NOT_ELIGIBLE",
        "RESEARCH_REPLACE_UNAVAILABLE_OR_INVALID",
        "RESEARCH_REPLACE_SLOT_INVALID",
        "RESEARCH_REPLACE_CURRENT_SELECTION_REQUIRED",
    ):
        from research_observation import active_research_blocked_ids, is_research_candidate_eligible

        res = state.get("research") or {}
        slots = res.get("slots") or []
        cands = res.get("candidates") or []
        is_start = reason.startswith("RESEARCH_START_")
        active_ids, blocked, xor_map = active_research_blocked_ids(res)
        eligible_cands = [
            c.get("id")
            for c in cands
            if is_research_candidate_eligible(c, blocked, require_native_flag=True)
        ][:max_alternatives]
        sec_tech = (decision or {}).get("secondary")
        cand_row = next((c for c in cands if isinstance(c, dict) and c.get("id") == sec_tech), None)
        cand_di = (cand_row or {}).get("decision_info") or {}
        cand_reqs = cand_di.get("requirements") or {}
        cand_peers = cand_reqs.get("mutually_exclusive_peers") or cand_di.get("mutually_exclusive_peers") or []
        peer_ids = sorted(
            (xor_map.get(sec_tech) or set())
            | {p.get("id") for p in cand_peers if isinstance(p, dict) and type(p.get("id")) is int and p.get("id") > 0}
        )
        xor_conflicts = [pid for pid in peer_ids if pid in active_ids]
        xor_prefix = ""
        if xor_conflicts or cand_reqs.get("xor_blocked") is True or (cand_row and not cand_row.get("native_start_check_passed", True) and peer_ids):
            conflict_id = xor_conflicts[0] if xor_conflicts else (peer_ids[0] if peer_ids else None)
            peer_name = next((s.get("technology") for s in slots if isinstance(s, dict) and s.get("technology_id") == conflict_id), None)
            if not peer_name:
                peer_name = next((p.get("name") for p in cand_peers if isinstance(p, dict) and p.get("id") == conflict_id), None)
            xor_prefix = (
                f"Tech {sec_tech} is mutually exclusive (XOR) with active/researched tech {conflict_id}"
                f"{f' ({peer_name})' if peer_name else ''}! "
            )
        if is_start:
            info["hint"] = xor_prefix + "For research.start, pass an idle slot index (parameter) and an eligible, non-XOR, non-completed-threshold candidate tech id (secondary)."
            slot_ids = [s.get("slot") for s in slots if isinstance(s, dict) and (s.get("technology_id") or 0) == 0]
        else:
            info["hint"] = xor_prefix + "For research.replace, pass an occupied slot index (parameter) and a candidate tech id with native_start_check_passed=true not already active or XOR-blocked."
            slot_ids = [s.get("slot") for s in slots if isinstance(s, dict) and (s.get("technology_id") or 0) > 0]
        info["legal_alternatives"] = {
            "slots": slot_ids,
            "candidates": eligible_cands,
        }
        return info

    if reason == "RESEARCH_SCIENTIST_ASSIGNMENT_NOT_ELIGIBLE":
        sp = (state.get("research") or {}).get("special_projects") or {}
        facs = sp.get("facilities") if isinstance(sp.get("facilities"), list) else []
        scis = sp.get("scientists") if isinstance(sp.get("scientists"), list) else []
        info["hint"] = (
            "For research.assign_scientist, pass an eligible facility id without an active project (parameter) "
            "and an idle available scientist id (secondary, or 0 to unattach)."
        )
        info["legal_alternatives"] = {
            "facilities": [
                {
                    "id": f.get("id"),
                    "building": f.get("building"),
                    "specializations": f.get("specializations"),
                    "assigned_scientist_id": f.get("assigned_scientist_id"),
                }
                for f in facs if isinstance(f, dict) and f.get("has_active_project") is not True
            ][:max_alternatives],
            "scientists": [
                {
                    "id": s.get("id"),
                    "key": s.get("key"),
                    "specializations": s.get("specializations"),
                }
                for s in scis if isinstance(s, dict) and s.get("available") is True and s.get("assigned") is not True
            ][:max_alternatives],
        }
        return info

    if reason in (
        "PRODUCTION_CREATE_PARAMETERS_INVALID",
        "PRODUCTION_CREATE_CAPABILITY_UNAVAILABLE",
        "PRODUCTION_CREATE_CHOICES_INVALID",
        "PRODUCTION_CREATE_CURRENT_CHOICE_REQUIRED",
        "PRODUCTION_CREATE_INELIGIBLE",
        "PRODUCTION_CREATE_EXPLICIT_CHOICE_REQUIRED",
    ):
        choices = (state.get("production") or {}).get("equipment_choices") or []
        info["hint"] = "Pick an equipment id (parameter) with military_line_supported=true and already_producing=false, with secondary=0."
        info["legal_alternatives"] = [
            {"equipment": c.get("equipment"), "name": c.get("name")}
            for c in choices if c.get("military_line_supported") is True and c.get("already_producing") is False
        ][:max_alternatives]
        return info

    if reason in (
        "PRODUCTION_ASSIGN_PARAMETERS_INVALID",
        "PRODUCTION_ASSIGN_LINE_NOT_FOUND",
        "PRODUCTION_ASSIGN_INSUFFICIENT_FACTORIES",
    ):
        prod = state.get("production") or {}
        avail = prod.get("available_military_factories")
        max_per_line = hoi4_defines.max_mil_factories_per_line(state)
        info["hint"] = (
            f"Pass parameter=<line> from production.lines[].line and secondary=0..{max_per_line} (or line.max_factories from loaded defines) as the exact NEW TOTAL factories on that line (0 deletes the line) "
            "(never an increment/delta; e.g. if req=4 and free_mils=0, assign(line, 2) requests 2 total, and zero out unused lines to 0 first); "
            "total net increases across a batch cannot exceed available_military_factories."
        )
        info["legal_alternatives"] = {
            "available_military_factories": avail,
            "lines": [
                {"line": ln.get("line"), "equipment": ln.get("equipment"), "requested_factories": ln.get("requested_factories")}
                for ln in (prod.get("lines") or [])[:max_alternatives]
            ],
        }
        return info

    if reason in (
        "CONSTRUCTION_QUEUE_INVALID_REQUEST",
        "CONSTRUCTION_QUEUE_INVALID_TYPE",
        "CONSTRUCTION_QUEUE_LOCATION_NOT_ELIGIBLE",
    ):
        con = state.get("construction") or {}
        civ_type = con.get("civilian_type")
        mil_type = con.get("military_type")
        info["hint"] = "Pick an unqueued eligible state id (parameter) and civilian_type or military_type (secondary)."
        info["legal_alternatives"] = {
            "civilian_type": civ_type,
            "military_type": mil_type,
            "locations": [
                {"id": loc.get("id"), "can_civ": loc.get("can_queue_civilian"), "can_mil": loc.get("can_queue_military")}
                for loc in (con.get("locations") or [])
                if loc.get("can_queue_civilian") or loc.get("can_queue_military")
            ][:max_alternatives],
        }
        return info

    if reason == "ARMY_TRAINING_CURRENT_SCOPE_REQUIRED":
        targets = ((state.get("military") or {}).get("armies") or {}).get("targets") or []
        startable = [t.get("index") for t in targets if (t.get("training") or {}).get("can_request_start") is True]
        stoppable = [t.get("index") for t in targets if (t.get("training") or {}).get("can_request_stop") is True]
        info["hint"] = (
            "military.army_training(army_index, 1) requires training.can_request_start=true "
            "(orders_count==0, all units stationary, not already exercising); do NOT retry when none qualify."
        )
        info["legal_alternatives"] = {
            "can_start_armies": startable[:max_alternatives],
            "can_stop_armies": stoppable[:max_alternatives],
        }
        return info

    if reason == "ARMY_ASSIGN_CURRENT_TARGET_REQUIRED":
        mil = state.get("military") or {}
        targets = ((mil.get("armies") or {}).get("targets") or [])
        target_ids = {t.get("id") for t in targets if t.get("can_receive_unit", t.get("eligible"))}
        preferred_id = targets[-1].get("id") if targets else None
        units = mil.get("units") or []
        candidates = [
            u.get("id")
            for u in units
            if not ((u.get("exercise") or {}).get("army") or {}).get("id")
            or (preferred_id and ((u.get("exercise") or {}).get("army") or {}).get("id") != preferred_id)
        ]
        if not candidates and target_ids:
            candidates = [u.get("id") for u in units]
        info["hint"] = (
            "Pass parameter=0, secondary=<1-based army index with can_receive_unit=true>, and unit=<16-hex id> "
            "that is NOT already in that target army."
        )
        info["legal_alternatives"] = {
            "targets": [
                {"index": t.get("index"), "id": t.get("id"), "can_receive_unit": t.get("can_receive_unit", t.get("eligible"))}
                for t in targets[:max_alternatives]
            ],
            "candidate_units": candidates[:max_alternatives],
        }
        return info

    if reason == "BATCH_SOLO_ONLY_OP":
        info["hint"] = (
            "Solo-only operation cannot appear inside any multi-item batch; "
            "emit it standalone via {\"turn\": T, \"decision\": {...}} instead."
        )
        return info

    if reason == "BATCH_OPTION_DEPENDENT_OP_MUST_BE_FIRST":
        info["hint"] = (
            "Quote/description-dependent operations (decisions.select, military.move/attack, declare_war, "
            "justify_state, frontline/offensive/leader/region assign) must run standalone or as batch index 0."
        )
        return info

    if reason in ("BATCH_TERMINAL_OP_MUST_BE_LAST", "CAMPAIGN_LOAD_CANNOT_BATCH", "INVALID_BATCH_DECISIONS"):
        info["hint"] = "Place option queries, military.deploy, and time.wait/time.advance only as the final element of a batch, and submit campaign.load standalone."
        return info

    if reason in (
        "MILITARY_REDEPLOY_UNAVAILABLE_OR_INVALID_INPUT",
        "REDEPLOY_CURRENT_IDLE_OWN_UNIT_REQUIRED",
        "REDEPLOY_OBSERVED_TARGET_OR_CURRENT_FRONTIER_QUOTE_REQUIRED",
        "REDEPLOY_UNIT_IN_COMBAT",
        "REDEPLOY_TARGET_IN_COMBAT",
    ):
        uid = (decision or {}).get("unit")
        target_p = (decision or {}).get("secondary")
        units = (state.get("military") or {}).get("units") or []
        u_obj = next((u for u in units if isinstance(u, dict) and u.get("id") == uid), None)
        if reason == "REDEPLOY_UNIT_IN_COMBAT":
            info["hint"] = (
                f"Unit {uid} is currently in active combat and HOI4 forbids strategic redeployment from combat. "
                "Either let the battle finish, pick a non-combat division, or use military.move to retreat to an adjacent friendly tile."
            )
        elif reason == "REDEPLOY_TARGET_IN_COMBAT":
            info["hint"] = (
                f"Target province {target_p} is currently in active combat; HOI4 refuses strategic redeployment directly into a live battle. "
                "Redeploy to an adjacent friendly rear province behind the battle, or march in with military.move."
            )
        elif isinstance(u_obj, dict) and (u_obj.get("destination") or 0) != 0:
            info["hint"] = (
                f"Unit {uid} is currently moving (destination={u_obj.get('destination')}); "
                "military.redeploy requires an idle unit (destination=0). Cancel its current move first."
            )
            info["fix"] = {"operation": "military.cancel", "unit": uid}
        else:
            info["hint"] = (
                "military.redeploy requires parameter=0, secondary=<own-controlled non-combat reachable province id>, "
                "and unit=<16-hex idle non-combat unit id> (NOT parameter=<province>)."
            )
        own_cid = ((snap.get("state") or {}).get("player_country") or {}).get("id")
        provs = ((state.get("map") or {}).get("provinces") or []) if isinstance(state.get("map"), dict) else []
        battle_provs = {
            b.get("province")
            for b in (((state.get("military") or {}).get("combat_context") or {}).get("battles") or [])
            if isinstance(b, dict) and isinstance(b.get("province"), int)
        }
        sample_provs = [
            p.get("id") for p in provs
            if isinstance(p, dict) and p.get("c") == own_cid and p.get("id") != (u_obj or {}).get("province") and p.get("id") not in battle_provs
        ][:max_alternatives]
        info["legal_alternatives"] = {
            "idle_units": [
                {"id": u.get("id"), "province": u.get("province")}
                for u in units
                if isinstance(u, dict) and (u.get("destination") or 0) == 0 and int(((u.get("combat") or {}).get("memberships") or 0)) == 0
            ][:max_alternatives],
            **({"sample_own_provinces": sample_provs} if sample_provs else {}),
        }
        return info

    if reason in ("UNSUPPORTED_TYPED_DECISION", "UNSUPPORTED_TYPED_ACTION"):
        allowed = ((snap.get("capabilities") or {}).get("actions") or {}).get("allowed") or []
        did_you_mean = difflib.get_close_matches(str(op or ""), [str(x) for x in allowed], n=4, cutoff=0.45)
        if op == "military.army_group_leader_options":
            info["hint"] = (
                "'military.army_group_leader_options' does NOT exist: army group leader assignment needs NO options query! "
                "Inspect hoi4_inspect_domain('military', 'commanders') and call "
                "military.army_group_leader_assign(parameter=<group_index>, secondary=<commander_index_or_name>) directly."
            )
            did_you_mean = ["military.army_group_leader_assign", "military.army_leader_options"]
        elif op == "military.unit_assign_order":
            info["hint"] = (
                "'military.unit_assign_order' does NOT exist. Use military.plan_assign(0, root_order_id, unit=<id>) "
                "to attach a division to a frontline/plan, or military.move / military.attack / military.redeploy for direct orders."
            )
            did_you_mean = ["military.plan_assign", "military.move", "military.attack", "military.redeploy"]
        elif isinstance(op, str) and op.endswith(".observe"):
            info["hint"] = (
                f"'{op}' is NOT a valid hoi4_act operation. To read game state use "
                "hoi4_observe_digest or hoi4_inspect_domain(domain=...) instead."
            )
        else:
            dym_txt = f" Did you mean: {', '.join(did_you_mean)}?" if did_you_mean else ""
            info["hint"] = (
                f"Operation '{op}' is not in the typed action allowlist.{dym_txt} "
                "Choose a supported operation from hoi4_act / capabilities.actions.allowed."
            )
        info["legal_alternatives"] = {
            **({"did_you_mean": did_you_mean} if did_you_mean else {}),
            "allowed_operations": allowed[:max_alternatives],
        }
        return info

    if isinstance(reason, str) and reason.startswith("NATIVE_ACTION_NOT_CONFIRMED:"):
        code = reason.split(":", 1)[1]
        uid = (decision or {}).get("unit")
        sec = (decision or {}).get("secondary")
        if op == "military.redeploy":
            info["hint"] = (
                f"Native HOI4 rejected military.redeploy(unit={uid}, target={sec}) with {code}. "
                "Common native causes: (1) target province is in active combat or enemy-controlled, "
                "(2) unit is in combat/retreating/moving, or (3) no connected friendly land/rail path exists between origin and target. "
                "Redeploy to an adjacent non-combat friendly rear province, or use military.move."
            )
        elif op == "military.cancel":
            info["hint"] = (
                f"Native HOI4 rejected military.cancel(unit={uid}) with {code}. "
                "The division has no natively cancellable movement order (may already be idle, defending in place, or retreating). "
                "Skip cancel and issue the next order directly, or check units domain for cancel.legal=true."
            )
        elif op == "military.army_create_all":
            info["hint"] = (
                f"Native HOI4 rejected military.army_create_all with {code}. "
                "Unassigned divisions may already be grouped or lack a valid theater; inspect military.armies or use military.army_assign / military.army_fill."
            )
        elif op in ("military.move", "military.attack"):
            info["hint"] = (
                f"Native HOI4 rejected {op}(unit={uid}, target={sec}) with {code}. "
                "The division's movement/combat eligibility changed or target is not legally adjacent/attackable. "
                "Re-query military.order_options(0, 0, unit=...) or retry with auto_quote=true."
            )
        elif op == "equipment.create_variant":
            info["hint"] = (
                f"Native HOI4 rejected equipment.create_variant with {code}. "
                "Common causes: insufficient Army/Air/Navy XP, missing required slot module, airframe thrust < weight, "
                "or module/upgrade not unlocked. Run hoi4_calculate('equipment_designer_optimizer') or "
                "equipment.create_variant(parameter=1, designer_spec=...) for exact native preview diagnostics."
            )
        elif op in ("occupation.set_law", "occupation.set_garrison_template"):
            info["hint"] = (
                f"Native HOI4 rejected {op} with {code}. "
                "Inspect hoi4_inspect_domain('politics', 'occupation') or run hoi4_calculate('occupation_garrison_optimizer') "
                "for legal occupation law indices, garrison template indices, and occupied country IDs."
            )
        elif op == "mio.unlock_trait":
            info["hint"] = (
                f"Native HOI4 rejected mio.unlock_trait with {code}. "
                "Ensure the MIO has available_trait_points >= 1 and the trait's prerequisites/mutual exclusions are satisfied "
                "(inspect hoi4_inspect_domain('production', 'mio_traits') for exact can_unlock=true trait indices)."
            )
        elif op == "research.start_special_project":
            info["hint"] = (
                f"Native HOI4 rejected research.start_special_project with {code}. "
                "Ensure the facility has an assigned scientist, no active project, matching specialization, and enough breakthrough points "
                "(inspect hoi4_inspect_domain('research', 'special_projects'))."
            )
        elif op.startswith("intelligence."):
            info["hint"] = (
                f"Native HOI4 rejected {op} with {code}. "
                "Inspect hoi4_inspect_domain('politics', 'intelligence') for agency creation/upgrade readiness (needs free civs), "
                "free operative slots, live operative 16-hex IDs, cryptology department status (upgrade_form_department), and required network strength."
            )
        elif op in ("military.naval_invasion_create", "military.paradrop_create"):
            info["hint"] = (
                f"Native HOI4 rejected {op} with {code}. "
                "For naval invasions: ensure origin province is an owned/allied naval base, target(s) are coastal land provinces sharing sea zones, "
                "and naval_plan_cap_reached=false. For paradrops: ensure army has paratrooper divisions, origin province has an airbase with enough transport planes in range, "
                "and air_plan_cap_reached=false."
            )
        elif op == "politics.change_subject_autonomy":
            info["hint"] = (
                f"Native HOI4 rejected politics.change_subject_autonomy with {code}. "
                "Inspect hoi4_inspect_domain('politics', 'autonomy') to verify can_lower_autonomy=true (subject points <= min_points & enough PP) "
                "or can_raise_autonomy=true."
            )
        elif op == "peace.select_action":
            info["hint"] = (
                f"Native HOI4 rejected peace.select_action with {code}. "
                "Verify option_index (1..N) or staged_index (0x10000|idx), sufficient score_available, and that stackable demands "
                "(1=dmz, 2=war_reparation, 3=resource_rights, 4=dismantle_military_industry) are applied only to Puppet/Force Government options where valid_stackables includes them."
            )
        else:
            op_txt = f" '{op}'" if op else ""
            info["hint"] = (
                f"Native HOI4 rejected{op_txt} with {code}. "
                "The session snapshot was resynced; inspect the affected entity's live state (or failed_decision) before retrying."
            )
        return info

    if reason in (
        "DESIGNER_UNAVAILABLE_OR_INVALID_SPEC",
        "DESIGNER_MODULE_NOT_UNLOCKED",
        "DESIGNER_MODULE_NOT_ALLOWED_IN_SLOT",
        "DESIGNER_UPGRADE_EXCEEDS_MAX",
    ):
        info["hint"] = (
            f"Equipment designer validation failed ({reason}). Inspect hoi4_inspect_domain('production', 'designer') "
            "or run hoi4_calculate('equipment_designer_optimizer') for exact unlocked type_key, base_variant, "
            "allowed_unlocked_modules per slot, and upgrade max_level values."
        )
        return info

    if reason in (
        "OCCUPATION_UNAVAILABLE_OR_INVALID_INPUT",
        "OCCUPATION_SET_LAW_NOT_ELIGIBLE",
        "OCCUPATION_SET_TEMPLATE_NOT_ELIGIBLE",
        "OCCUPATION_COUNTRY_NOT_OCCUPIED",
    ):
        info["hint"] = (
            f"Occupation action rejected ({reason}). Inspect hoi4_inspect_domain('politics', 'occupation') "
            "or call hoi4_calculate('occupation_garrison_optimizer') for legal law/template indices and occupied country IDs."
        )
        return info

    if reason in ("MILITARY_ABILITY_NOT_ELIGIBLE", "LEADER_LEARN_TRAIT_NOT_ELIGIBLE"):
        mil = state.get("military") if isinstance(state.get("military"), dict) else {}
        cmds = ((mil.get("commanders") or {}).get("targets") or [])
        armies = ((mil.get("armies") or {}).get("targets") or [])
        army_by_lref = {
            (a.get("leader_ref") or a.get("leader")): a.get("index")
            for a in armies
            if isinstance(a, dict) and (a.get("leader_ref") or a.get("leader"))
        }
        eligible_cmdrs = []
        for c in cmds:
            if not isinstance(c, dict):
                continue
            ldr = c.get("leader") or {}
            lid = ldr.get("id")
            if reason == "MILITARY_ABILITY_NOT_ELIGIBLE":
                abs_list = c.get("abilities") or ldr.get("abilities") or []
                if abs_list:
                    eligible_cmdrs.append({
                        "commander_index": c.get("index"),
                        "name": ldr.get("name"),
                        "army_index": army_by_lref.get(lid),
                        "abilities": [
                            {"index": a.get("index"), "key": a.get("key"), "cp_cost": a.get("cp_cost"), "can_activate": a.get("can_activate"), "active": a.get("active"), "on_cooldown": a.get("on_cooldown")}
                            for a in abs_list[:6] if isinstance(a, dict)
                        ],
                    })
            else:
                lt_list = c.get("learnable_traits") or ldr.get("learnable_traits") or []
                if lt_list:
                    eligible_cmdrs.append({
                        "commander_index": c.get("index"),
                        "name": ldr.get("name"),
                        "slots": c.get("available_trait_slots") or ldr.get("available_trait_slots"),
                        "learnable_traits": [{"index": t.get("index"), "key": t.get("key"), "affordable": t.get("affordable")} for t in lt_list[:6] if isinstance(t, dict)],
                    })
        info["available_commanders"] = eligible_cmdrs[:8]
        info["command_power"] = mil.get("command_power")
        info["hint"] = (
            f"{reason}: parameter is commander_index (from military.commanders[].index; you may also pass 'army:<N>' or commander name). "
            "Check available_commanders for exact commander_index, ability/trait index, CP cost, and cooldown state."
        )
        return info

    if reason in ("MIO_TRAITS_UNAVAILABLE_OR_INVALID_INPUT", "MIO_TRAIT_NOT_UNLOCKABLE"):
        info["hint"] = (
            f"MIO trait action rejected ({reason}). Inspect hoi4_inspect_domain('production', 'mio_traits') "
            "for MIOs with available_trait_points > 0 and traits where can_unlock=true."
        )
        return info

    if reason in ("SPECIAL_PROJECT_START_INVALID_INPUT", "SPECIAL_PROJECT_START_NOT_ELIGIBLE"):
        info["hint"] = (
            f"Special project start rejected ({reason}). Inspect hoi4_inspect_domain('research', 'special_projects') "
            "for idle facilities with an assigned scientist and projects with can_start=true."
        )
        return info

    if reason in (
        "INTELLIGENCE_UNAVAILABLE_OR_INVALID_INPUT",
        "INTELLIGENCE_CREATE_AGENCY_NOT_ELIGIBLE",
        "INTELLIGENCE_UPGRADE_NOT_ELIGIBLE",
        "INTELLIGENCE_RECRUIT_NOT_ELIGIBLE",
        "INTELLIGENCE_MISSION_NOT_ELIGIBLE",
        "INTEL_OPERATION_SPEC_INVALID",
        "CRYPTOLOGY_NOT_ELIGIBLE",
        "CRYPTOLOGY_NOT_ACTIVE",
        "CRYPTOLOGY_NOT_READY_TO_ACTIVATE",
    ):
        info["hint"] = (
            f"Intelligence/Cryptology action rejected ({reason}). Inspect hoi4_inspect_domain('politics', 'intelligence') "
            "for agency status, upgrade_form_department (required for cryptology), decryption targets (can_activate_bonus=true), and operations_catalog."
        )
        return info

    if reason in ("INVASION_OR_PARADROP_SPEC_INVALID", "INVASION_OR_PARADROP_NOT_ELIGIBLE"):
        info["hint"] = (
            f"Naval invasion / paradrop action rejected ({reason}). Pass parameter=army_index, secondary=origin_port_or_airbase_province, "
            "and invasion_spec={targets:[coastal_or_drop_prov,...], floating_harbor:bool, units:[...]}. "
            "Inspect military.armies and military.invasion_capacities."
        )
        return info

    if reason in ("AUTONOMY_CHANGE_INVALID_INPUT", "AUTONOMY_CHANGE_NOT_ELIGIBLE"):
        info["hint"] = (
            f"Subject autonomy action rejected ({reason}). Inspect hoi4_inspect_domain('politics', 'autonomy') "
            "for subjects with can_lower_autonomy=true (or can_annex=true) and sufficient PP."
        )
        return info

    info["hint"] = "Inspect current digest candidates/capabilities and submit a legal decision matching this action_revision."
    return info


def _quote_matches_current_revision(opts, state, decision):
    if not isinstance(opts, dict):
        return False
    snap = state.get("snapshot") or {}
    ctx = opts.get("context") or {}
    param = (decision or {}).get("parameter")
    return (
        opts.get("available") is True
        and opts.get("complete") is True
        and opts.get("target_country_id") == param
        and all(ctx.get(k) == snap.get(k) for k in ("session", "world", "action_revision"))
    )


def _war_justification_feedback(info, state, decision, max_alternatives):
    opts = state.get("war_justification_options") or {}
    rows = opts.get("options") or [] if isinstance(opts, dict) else []
    if not _quote_matches_current_revision(opts, state, decision) or not rows:
        info["hint"] = "Query diplomacy.justification_options(country_id, 0) immediately beforehand in the current action_revision."
        return info

    scale = float((rows[0] if isinstance(rows[0], dict) else {}).get("fixed_scale") or 100000) or 100000.0
    try:
        pp = float(opts.get("political_power_raw") or 0) / scale
    except (TypeError, ValueError):
        pp = 0.0
    legal_rows = [r for r in rows if isinstance(r, dict) and r.get("can_start") is True]
    if legal_rows:
        info["hint"] = "Pick a state_id (secondary) with can_start=true from legal_alternatives."
        info["legal_alternatives"] = [
            {"state_id": r.get("state_id"), "state_name": r.get("state_name")}
            for r in legal_rows[:max_alternatives]
        ]
        return info

    sec = (decision or {}).get("secondary")
    chosen = next((r for r in rows if isinstance(r, dict) and r.get("state_id") == sec), rows[0])
    try:
        cost = float((chosen or {}).get("initial_political_power_cost_raw") or 0) / scale
    except (TypeError, ValueError):
        cost = 0.0
    if opts.get("already_justifying"):
        info["hint"] = "Already justifying war against this target; call time.wait instead of retrying justification_options/justify_state."
    elif cost > pp:
        info["hint"] = (
            f"Cannot justify yet: insufficient political power ({pp:.2f} PP < {cost:.2f} PP required). "
            "Advance time via time.wait(parameter=168, secondary=0) to earn PP; do NOT loop justification_options!"
        )
    else:
        reason_txt = (chosen or {}).get("native_reason") or "ineligible"
        info["hint"] = (
            f"Target is not eligible for war justification right now (can_start=false, {reason_txt}). "
            "Advance time via time.wait or choose a different target; do NOT loop justification_options!"
        )
    info["legal_alternatives"] = [
        {
            "state_id": r.get("state_id"),
            "state_name": r.get("state_name"),
            "pp": round(pp, 2),
            "pp_cost": round(float(r.get("initial_political_power_cost_raw") or 0) / scale, 2),
            "can_start": r.get("can_start"),
        }
        for r in rows[:max_alternatives]
        if isinstance(r, dict)
    ]
    return info


def _declaration_feedback(info, state, decision, max_alternatives):
    opts = state.get("declaration_options") or {}
    rows = opts.get("options") or [] if isinstance(opts, dict) else []
    if not _quote_matches_current_revision(opts, state, decision):
        info["hint"] = "Query diplomacy.declaration_options(country_id, 0) immediately beforehand in the current action_revision."
        return info

    if opts.get("at_war") is True:
        info["hint"] = "Already at war with this country; do NOT retry declaration_options or declare_war."
        return info

    legal_rows = [r for r in rows if isinstance(r, dict) and r.get("can_declare") is True]
    if legal_rows:
        info["hint"] = "Pass secondary=<index> from legal_alternatives where can_declare=true."
        info["legal_alternatives"] = [
            {"index": r.get("index"), "goal_type": r.get("goal_type")}
            for r in legal_rows[:max_alternatives]
        ]
        return info

    info["hint"] = (
        "No war goal can currently be declared against this target (can_declare=false or none finished); "
        "call time.wait for justification completion or verify target rather than looping declaration_options."
    )
    info["legal_alternatives"] = [
        {"index": r.get("index"), "can_declare": r.get("can_declare"), "native_reason": r.get("native_reason")}
        for r in rows[:max_alternatives]
        if isinstance(r, dict)
    ]
    return info

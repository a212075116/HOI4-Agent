"""Pluggable closed-loop LLM player driver over RecoverablePlayerSession.

Uses compact hierarchical digests (`--emit digest`), multi-action batched setup
turns, composable attention wait presets, bounded local read-only domain
inspections, and enriched rejection recovery hints while enforcing all singleplayer
safety, revision pinning, and budget constraints in `RecoverablePlayerSession`.
"""
import argparse
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from attention_policy import build_attention_config
import batch_helpers
import episode
import player_session as base
import player_session_recoverable as recoverable
from state_digest import ALL_SECTIONS, extract_domain_detail
import strategic_planner

MAX_INSPECTIONS_PER_TURN = 3
MAX_PLAN_UPDATES_PER_TURN = 2

_ZERO_PARAM_OPS = frozenset({
    "military.order_options", "military.move", "military.attack", "military.redeploy",
    "military.cancel", "military.army_assign", "military.army_create", "military.army_create_all",
    "military.exercise", "military.plan_assign", "peace.submit", "peace.done", "research.close_screen",
    "air.training", "air.region_options", "air.assign_region", "air.mission_enable", "air.mission_disable",
    "navy.fleet_region_options", "navy.add_fleet_region", "navy.set_mission", "navy.return_home",
})

OPERATION_CHEATSHEET = (
    "Operations (world and action_revision must match meta on every decision; use ONLY ops in digest.meta.allowed_operations):\n"
    "- research.start / research.replace: parameter=slot_index, secondary=tech_id (auto-closes research screen when all slots are filled or right before time.wait); research.close_screen: parameter=0, secondary=0 (manual close only if research.tech_screen_open=true remains)\n"
    "- research.assign_scientist: parameter=facility_id (from domains.research.special_projects.facilities or bot_strategy.special_projects.recommended_assignments), secondary=scientist_id (idle available scientist matching facility specialization, or 0 to unattach)\n"
    "- focus.select: parameter=focus_id, secondary=0\n"
    "- construction.queue: parameter=state_id, secondary=building_type (civilian_type or military_type)\n"
    "- production.create: parameter=<integer equipment token from col 0 of domains.production.equipment_choices where mil_supported=true and already_producing=false, NEVER a string>, secondary=0 (TERMINAL: must be last in batch or solo)\n"
    "- production.assign: parameter=line_index (from production.lines[].line), secondary=NEW TOTAL requested factories on that line (0..max_factories from loaded defines, vanilla 150; 0 DELETES the line; REPLACES line.req - NEVER pass an increment/delta! e.g. if req=4 and you want +2, pass secondary=6, NOT 2)\n"
    "- production.set_mio: parameter=line_index, secondary=mio_id (unlocked MIO with has_capacity=true from production.mios, or 65535/0xffff to clear)\n"
    "- politics.appoint_advisor: parameter=advisor_id (political advisors, military chiefs, high command, and theorists from domains.politics.advisors.candidates or bot_strategy.politics.available_advisors), secondary=0\n"
    "- politics.select_law: parameter=law_id, secondary=0; politics.select_idea: parameter=idea_id (industrial concerns, materiel/tank/aircraft/ship designers, and command spirits from domains.politics.ideas with can_select=true, installed=false), secondary=0; politics.replace_idea: parameter=old_installed_id, secondary=new_idea_id (same group)\n"
    "- officer_corps.unlock_grand_doctrine: parameter=grand_id, secondary=0; officer_corps.unlock_sub_doctrine: parameter=action_id, secondary=0 (use IDs from bot_strategy.politics.officer_corps_doctrines or politics.doctrines)\n"
    "- events.choose: parameter=event_id, secondary=option_index; events.dismiss_popup: parameter=popup_id (from alerts.pending_popups / domains.events.popups), secondary=0\n"
    "- decisions.describe / decisions.select: parameter=decision_id, secondary=0\n"
    "- diplomacy.justification_options / declaration_options: parameter=country_id (from diplomacy.targets), secondary=0\n"
    "- diplomacy.justify_state: parameter=country_id, secondary=state_id (from justification_options); diplomacy.declare_war: parameter=country_id, secondary=goal_index (1-based index from declaration_options)\n"
    "- diplomacy.improve_relations / diplomacy.stop_improving: DO NOT waste Political Power on improve_relations unless a chosen National Focus or alliance prerequisite explicitly requires opinion with that target country\n"
    "- peace.select_take_state: parameter=target_country, secondary=state_id; peace.submit / peace.done: parameter=0, secondary=0\n"
    "- trade.import: parameter=quote_id, secondary=units; trade.modify: parameter=contract_id, secondary=units; trade.cancel: parameter=contract_id, secondary=0\n"
    "- military.train: parameter=template_index, secondary=province_id; military.deploy: wait for native_deploy_allowed=true, then parameter=group_index, secondary=line_index; military.template_update: parameter=(tmpl_idx<<16)|(grid_kind<<12)|(x<<4)|y (use bot_strategy.military.template_actions), secondary=definition_id_or_0 (TERMINAL)\n"
    "- military.order_options / military.move / military.attack / military.redeploy / military.cancel: unit=<16-hex>, parameter=0, secondary=target_province (0 for options/cancel); only ONE unit quote is cached in ordinary_order_options at a time - ALWAYS attack/move with the already-quoted unit (standalone or batch[0]) BEFORE calling military.order_options for a different unit (never overwrite an unused quote)\n"
    "- military.army_create_all: parameter=0, secondary=0 (TERMINAL, groups all unassigned flat units when no army has free slots); military.army_split_half: parameter=army_index, secondary=0 (SOLO-ONLY, splits oversized army in half); military.army_group_create: parameter=army_index, secondary=0 (SOLO-ONLY); military.army_group_assign: parameter=army_index, secondary=group_index (SOLO-ONLY); military.army_group_leader_assign: parameter=group_index, secondary=commander_index (SOLO-ONLY, rank_code=0 Field Marshal, or 0 to remove); military.leader_promote: parameter=commander_index, secondary=0 (SOLO-ONLY, costs CP when rank_code=1 & can_promote=true); military.leader_recruit: parameter=1(General)|2(Admiral), secondary=0 (SOLO-ONLY, recruits a new commander when can_recruit_general/admiral=true)\n"
    "- military.army_create: parameter=0, secondary=0, unit=<16-hex> (TERMINAL: must be last/solo so new army index appears before army_assign); military.army_assign: parameter=0, secondary=army_index (1-based target index from armies.targets, never repeat a unit already in that army), unit=<16-hex>\n"
    "- military.exercise: parameter=0, secondary=1(start)|0(stop), unit=<16-hex>; military.army_training: parameter=army_index, secondary=1(start)|0(stop) (ONLY call if army.can_train_start=true for 1 or army.can_train_stop=true for 0)\n"
    "- military.army_leader_options(army_index, 0) -> military.army_leader_assign(army_index, candidate_index) (only if army.eligible=true)\n"
    "- military.frontline_options(army_index, 0) -> military.frontline_create(army_index, option_index) / frontline_delete(army_index, order_id) (only 1 frontline per army and army cannot exercise while creating: if training.enabled=true stop first via army_training(army_index, 0); if orders exist and can_create=false call frontline_delete first; if frontline_ready=true prewar keep it and do NOT query frontline_options or delete/recreate)\n"
    "- military.offensive_options(army_index, 0) -> military.offensive_create(army_index, option_index) / offensive_delete(army_index, order_id) (in active_war only pick options with at_war_with_controller=true; launch attacks for ALL idle frontier divisions in bot_strategy.military.attack_targets / military.attack_hints across multiple border provinces BEFORE waiting so the whole front advances in parallel)\n"
    "- military.plan_enable(army_index, root_order_id) / plan_disable(army_index, root_order_id); plan_assign(0, offensive_order_id, unit=<16-hex>)\n"
    "- supply.set_motorization: parameter=supply_node_or_army, secondary=level; air.* / navy.* only if in allowed_operations\n"
    "- time.wait: parameter=hours (1..max_hours; use 360..720 in peace/justification as wait auto-interrupts on idle research/focus/events/peace, 24..72 with attention_preset='combat_watch' ONLY when in_combat=0 to catch battle start, and 24..168 with attention_preset='standard' while battles are already active so WATCHED_UNIT_IN_COMBAT does not interrupt at 0h), secondary=0, optional attention_preset='standard'|'combat_watch'\n"
    "- campaign.save: parameter=slot, secondary=0 (only via solo decision)\n"
)


def build_system_prompt(goal=None):
    """Build concise system instructions for structured HOI4 JSON turn decisions."""
    goal_line = f"\nSession Goal: {goal}\n" if goal else "\nGoal: Play coherently, keep research/focus/industry active, build forces, and win wars cleanly.\n"
    return (
        "You control a Hearts of Iron IV country solely through validated structured JSON commands.\n"
        "Respond with ONE JSON object and no commentary outside JSON.\n"
        + goal_line
        + "\nAdvisory & Safety Rules:\n"
        "- digest.domains.bot_strategy summarizes strategic scaffolding (phase, focus_priority, research, economy, military, politics, diplomacy, peace); follow it while adapting to live combat and diplomacy.\n"
        "- Global Strategic Planning (dual-cadence, non-conflicting): at campaign opening (`alerts.strategic_plan_due` / `meta.strategic_plan.due`) inspect the FULL National Focus Tree via `{\"turn\": T, \"inspect\": {\"domain\": \"focus\", \"filter_id\": \"all\"}}` (or `\"tree\"`), audit global situation, and record your comprehensive plan (Focus, Research, Political Power `pp_spending_plan`, Officer Corps & Templates `doctrine_and_template_plan`, Industry, Military & Frontlines `战线`, Diplomacy/War) via `{\"turn\": T, \"plan\": {\"overall_strategy\": \"...\", \"focus_roadmap\": [...], \"research_priorities\": [...], \"pp_spending_plan\": \"...\", \"doctrine_and_template_plan\": \"...\", \"industrial_plan\": \"...\", \"military_and_frontline_plan\": \"...\", \"diplomacy_and_war_plan\": \"...\", \"custom_interval_days\": 90}}` BEFORE `time.wait`. Refresh plans whenever the default 6-month (`semi_annual_global_plan`) or your own `custom_cadence_plan` fires.\n"
        "- Hard Readiness Gate & Proactive Frontlines (`战线` / `漏防`): `time.wait` is HARD-BLOCKED (`UNRESOLVED_SETUP_ALERTS_BLOCK_TIME_WAIT`) whenever `idle_civ_factories`, `idle_mil_factories`, or `unassigned_divisions` is unresolved! Proactively draw frontlines (`military.frontline_options` -> `military.frontline_create`) as soon as armies/army groups are organized (`alerts.armies_missing_frontline`), assign different armies to distinct enemy border sections instead of stacking on neutral neighbors, NEVER create/enable offensives against neutral countries (`at_war_with_controller=false`), and ensure border frontlines exist before `diplomacy.declare_war`.\n"
        "- Popups, Research Facilities & UI hygiene: dismiss ALL open alerts in `alerts.pending_popups` / `bot_strategy.popups_to_dismiss` (`events.dismiss_popup(id, 0)`); assign idle available scientists to matching facilities in `bot_strategy.special_projects` via `research.assign_scientist(facility_id, scientist_id)`; note `research.start`/`replace` auto-close `tech_screen_open` once all slots fill or before `time.wait` (call `research.close_screen(0, 0)` only if `tech_screen_open=true` still remains).\n"
        "- Research priority: Industry & Electronics/Computing > Infantry/Artillery/Support > Viable Medium/Light Armor (no Heavy/Super-Heavy tanks) > Fighters & CAS; NEVER research Naval tech when useful land/industrial techs exist.\n"
        "- Industrial buildup: follow bot_strategy.economy.buildup_stage - queue ONLY civilian factories (`civilian_type`) during `civilian_buildup` (`year < 1938` peacetime/prewar), then switch to military factories (`military_type`); NEVER build naval dockyards.\n"
        "- Template-aligned production & MIOs: only produce equipment needed by `military.training.templates[].eq` / `division_shortfalls` plus Fighters/CAS; apply `bot_strategy.military.template_actions` via `military.template_update`, zero out `bot_strategy.economy.unused_or_excess_lines` (`production.assign(line, 0)`), assign unlocked MIOs via `production.set_mio`, and for `production.assign` ALWAYS pass the exact NEW TOTAL factories (never an increment).\n"
        "- Army organization: follow `bot_strategy.military.next_step` - bulk-create via `military.army_create_all`, assign Generals (`army_leader_options`/`assign`), repeat `military.army_split_half` until every army is `<= max_divisions`, create/assign Army Groups (`army_group_create`, `army_group_assign`) and appoint a Field Marshal (`army_group_leader_assign` or promote via `leader_promote` when `CP >= 40`) before `time.wait`.\n"
        "- Politics, Advisors, Concerns & Officer Corps: prioritize Political Power on `bot_strategy.politics.priority_laws` (`politics.select_law`), key advisors (`politics.appoint_advisor` from `bot_strategy.politics.available_advisors`), and industrial/design concerns (`politics.select_idea` from `bot_strategy.politics.available_concerns_designers`) BEFORE minor `decisions.select`; follow `bot_strategy.politics.spending_guidance`, only take `decisions.select` when `bot_strategy.politics.decision_next_step` recommends one (or urgent/free MEFO management), unlock Officer Corps doctrines (`officer_corps.unlock_grand_doctrine` / `officer_corps.unlock_sub_doctrine`), and NEVER waste PP on `diplomacy.improve_relations` unless required by a chosen National Focus.\n"
        "- ONLY issue operations present in digest.meta.allowed_operations. Never invent string IDs where integers are required.\n"
        "- NEVER defer urgent setup (open popups/tech screen, armies/leaders/splits/groups, unassigned divisions, missing frontlines/offensives, diplomacy justification/declaration when ready) behind time.wait: emit setup or query ops FIRST, and only call time.wait when operational steps for the current pause are done.\n"
        "\nTurn response formats:\n"
        '1) Single action: {"turn": T, "decision": {"operation": "...", "parameter": 0, "secondary": 0, "world": W, "action_revision": R, "reason": "..."}}\n'
        '2) Batched actions (1..16 consecutive ops): {"turn": T, "batch": [decision1, decision2, ...]}\n'
        '   Rules: NEVER put SOLO-ONLY ops (military.army_split_half, military.leader_promote, military.army_group_create, military.army_group_assign, military.army_group_leader_assign, military.frontline_create, military.offensive_create, military.offensive_create_selected, military.army_leader_assign, diplomacy.declare_war, diplomacy.justify_state, peace.select_take_state, peace.submit, peace.done) inside any multi-item batch - emit ONLY standalone {"turn":T,"decision":{...}} for those! For multi-item batches: put index-0-only ops (decisions.select, military.move/attack, air.assign_region, navy.add_fleet_region) ONLY at idx 0; put at most ONE terminal op (*_options, decisions.describe, military.deploy, military.army_create, military.army_create_all, military.template_update, military.frontline_delete, military.offensive_delete, military.plan_enable/disable, production.create, time.wait/advance) and ONLY as the LAST element; never put campaign.load in a batch.\n'
        '   Prerequisite queries: run decisions.describe before decisions.select; military.order_options before move/attack; declaration_options/justification_options before war/justification; army_leader/frontline/offensive_options before assign/create.\n'
        '3) Optional read-only inspection (does not spend an action): {"turn": T, "inspect": {"domain": "focus", "filter_id": "all"}} (or domain="military", filter_id="frontlines"|"<unit hex>")\n'
        '4) Optional strategic plan update (does not spend an action): {"turn": T, "plan": {"overall_strategy": "...", "focus_roadmap": [...], "research_priorities": [...], "industrial_plan": "...", "military_and_frontline_plan": "...", "diplomacy_and_war_plan": "...", "custom_interval_days": 90, "review_scope": "auto"}}\n'
        '5) Stop playing: {"turn": T, "stop": "short explanation"}\n'
        'Strict schema: keep reasoning concise; allowed decision keys ONLY are operation, parameter, secondary, world, action_revision, reason (plus optional unit, attention or attention_preset on time.wait, selected_units). NEVER add extra keys (e.g. secondary_note, name, comment).\n\n'
        + OPERATION_CHEATSHEET
    )


def build_turn_prompt(event, *, history=(), inspection=None, plan_status=None, format_error=None):
    """Render the current digest observation, rejection feedback, and brief recent history."""
    payload = {"turn": event.get("turn")}
    if format_error is not None:
        payload["format_error"] = format_error
    if "previous_rejection" in event:
        payload["previous_rejection"] = event["previous_rejection"]
    payload.update({
        "remaining": event.get("remaining"),
        "world": event.get("world"),
        "action_revision": event.get("action_revision"),
        "digest": event.get("digest"),
    })
    if history:
        payload["recent_steps"] = list(history[-6:])
    if inspection is not None:
        payload["requested_inspection"] = inspection
    if plan_status is not None:
        payload["strategic_plan_updated"] = plan_status
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def extract_json_object(raw_text):
    """Extract and strictly parse one JSON object from raw LLM output text."""
    if isinstance(raw_text, dict):
        return raw_text
    if not isinstance(raw_text, str):
        raise ValueError("MODEL_OUTPUT_NOT_TEXT")
    stripped = raw_text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", stripped, flags=re.DOTALL)
    if fence:
        stripped = fence.group(1)
    elif not stripped.startswith("{"):
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start != -1 and end > start:
            stripped = stripped[start:end + 1]
    return base.parse_message(stripped)


def normalize_model_message(state, message):
    """Expand optional high-level `attention_preset` and validate envelope schema before dispatch."""
    if not isinstance(message, dict):
        raise ValueError("MESSAGE_OBJECT_REQUIRED")
    out = dict(message)
    extra_top = set(out) - {"turn", "decision", "batch", "stop"}
    if extra_top:
        raise ValueError("UNKNOWN_TOP_LEVEL_FIELDS:" + ",".join(sorted(extra_top)))
    modes = [k for k in ("decision", "batch", "stop") if k in out]
    if len(modes) != 1:
        raise ValueError("EXACTLY_ONE_OF_DECISION_BATCH_OR_STOP_REQUIRED")
    if "stop" in out:
        if not isinstance(out["stop"], str) or not out["stop"].strip():
            raise ValueError("STOP_REASON_REQUIRED")
        return out
    if "decision" in out:
        if not isinstance(out["decision"], dict):
            raise ValueError("DECISION_OBJECT_REQUIRED")
        norm = _normalize_decision(state, out["decision"])
        _validate_decision_shape(norm)
        out["decision"] = norm
        return out
    batch = out["batch"]
    if not isinstance(batch, list) or not 1 <= len(batch) <= batch_helpers.MAX_BATCH_ACTIONS:
        raise ValueError("INVALID_BATCH_DECISIONS")
    normalized_batch = []
    for item in batch:
        norm = _normalize_decision(state, item) if isinstance(item, dict) else item
        _validate_decision_shape(norm)
        normalized_batch.append(norm)
    out["batch"] = normalized_batch
    return out


def _validate_decision_shape(decision):
    if not isinstance(decision, dict):
        raise ValueError("DECISION_OBJECT_REQUIRED")
    extra_fields = set(decision) - batch_helpers.ALLOWED_DECISION_FIELDS
    if extra_fields:
        raise ValueError(
            "UNKNOWN_DECISION_FIELD:" + ",".join(sorted(extra_fields))
            + ";allowed=" + ",".join(sorted(batch_helpers.ALLOWED_DECISION_FIELDS))
        )
    batch_helpers.validate_decision_envelope(decision)
    op = decision.get("operation")
    if not isinstance(op, str) or op not in episode.ALLOWED:
        raise ValueError("UNKNOWN_OPERATION:" + str(op))
    if type(decision.get("parameter")) is not int:
        raise ValueError(f"INTEGER_PARAM_REQUIRED:op={op},got={decision.get('parameter')!r}")
    if type(decision.get("secondary")) is not int:
        raise ValueError(f"INTEGER_SECONDARY_REQUIRED:op={op},got={decision.get('secondary')!r}")
    if op in batch_helpers.UNIT_ALLOWED_OPERATIONS:
        unit = decision.get("unit")
        if not isinstance(unit, str) or not re.fullmatch(r"[0-9a-f]{16}", unit) or int(unit, 16) == 0:
            raise ValueError(
                f"UNIT_ID_REQUIRED:{op} requires unit='<16-hex>' "
                "(copy from domains.military.units or military.attack_hints / bot_advice.attack_targets)"
            )


def _validate_turn_message_context(event, message, *, allow_campaign_load=False):
    if type(message.get("turn")) is not int or message.get("turn") != event.get("turn"):
        raise ValueError(f"TURN_MISMATCH:expected={event.get('turn')}")
    if "stop" in message:
        return
    expected_world = event.get("world")
    expected_rev = event.get("action_revision")
    remaining = event.get("remaining") or {}
    if "decision" in message:
        dec = message["decision"]
        if dec.get("world") != expected_world or dec.get("action_revision") != expected_rev:
            raise ValueError(f"DECISION_CONTEXT_MISMATCH:world={expected_world},action_revision={expected_rev}")
        if dec.get("operation") == "campaign.load" and not allow_campaign_load:
            raise ValueError("CAMPAIGN_LOAD_DISABLED_IN_PLAY_SESSION")
        return
    batch = message["batch"]
    max_actions = remaining.get("actions")
    if isinstance(max_actions, int) and len(batch) > max_actions:
        raise ValueError(f"ACTION_BUDGET_EXCEEDED:remaining={max_actions}")
    planned_hours = 0
    for idx, dec in enumerate(batch):
        if dec.get("world") != expected_world or dec.get("action_revision") != expected_rev:
            raise ValueError(f"DECISION_CONTEXT_MISMATCH:world={expected_world},action_revision={expected_rev}")
        op = dec.get("operation")
        if op == "campaign.load":
            if len(batch) > 1:
                raise ValueError("CAMPAIGN_LOAD_CANNOT_BATCH")
            if not allow_campaign_load:
                raise ValueError("CAMPAIGN_LOAD_DISABLED_IN_PLAY_SESSION")
        if len(batch) > 1 and op in batch_helpers.REQUIRES_INITIAL_REVISION_OPERATIONS and op in batch_helpers.TERMINAL_BATCH_OPERATIONS:
            raise ValueError(
                f"BATCH_SOLO_ONLY_OP:{op}: {op} is BOTH option-dependent and state-mutating so batch len MUST be 1; "
                f"emit ONLY a standalone {{\"turn\":...,\"decision\":...}} for {op} and execute other ops on the next turn"
            )
        if op in batch_helpers.REQUIRES_INITIAL_REVISION_OPERATIONS and idx > 0:
            raise ValueError(f"BATCH_OPTION_DEPENDENT_OP_MUST_BE_FIRST:{op}@idx={idx}")
        if op in batch_helpers.TERMINAL_BATCH_OPERATIONS and idx < len(batch) - 1:
            nxt = batch[idx + 1].get("operation") if isinstance(batch[idx + 1], dict) else "next"
            raise ValueError(
                f"BATCH_TERMINAL_OP_MUST_BE_LAST:{op}@idx={idx}: {op} MUST be last or standalone and CANNOT be followed by {nxt} "
                f"(batch len={len(batch)}); submit ONLY non-terminal ops before {op}, OR emit a single {{\"turn\":...,\"decision\":...}} for {op} and do {nxt} next turn"
            )
        if op in ("time.advance", "time.wait") and dec.get("parameter", 0) > 0:
            planned_hours += dec["parameter"]
    max_hours = remaining.get("hours")
    if isinstance(max_hours, int) and planned_hours > max_hours:
        raise ValueError(f"GAME_HOUR_BUDGET_EXCEEDED:remaining={max_hours}")


def resolve_attention_preset(state, preset):
    """Expand a high-level attention preset name into a validated attention config."""
    att = build_attention_config(state, preset=preset)
    caps = (state.get("snapshot") or {}).get("capabilities") or {} if isinstance(state, dict) else {}
    ng = caps.get("native_groups") or {}
    if ng.get("bridge") is False and ng.get("diag") is True and isinstance(att, dict):
        att = dict(att)
        att["research_idle"] = True
        att["focus_idle"] = True
        att["required_events"] = True
    return att


def _normalize_decision(state, decision):
    out = dict(decision)
    if "secondary" not in out:
        out["secondary"] = 0
    if "parameter" not in out and out.get("operation") in _ZERO_PARAM_OPS:
        out["parameter"] = 0
    preset = out.pop("attention_preset", None)
    if preset is not None:
        if out.get("operation") not in ("time.wait", "time.advance"):
            raise ValueError("ATTENTION_PRESET_ONLY_FOR_TIME_WAIT")
        if "attention" in out:
            raise ValueError("CONFLICTING_ATTENTION_AND_PRESET")
        out["attention"] = resolve_attention_preset(state, preset)
        out["operation"] = "time.wait"
    return out


def _validate_endpoint_url(url):
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("INVALID_LLM_BASE_URL")
    host = (parsed.hostname or "").lower()
    is_loopback = host == "localhost"
    if not is_loopback:
        try:
            is_loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            is_loopback = False
    if parsed.scheme == "http" and not is_loopback:
        raise ValueError("INSECURE_NON_LOOPBACK_HTTP_URL")
    return url.rstrip("/")


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("LLM_ENDPOINT_REDIRECT_BLOCKED")


class OpenAICompatibleClient:
    """Minimal stdlib client for `/v1/chat/completions` OpenAI-compatible endpoints."""

    def __init__(
        self,
        base_url,
        model,
        *,
        api_key=None,
        temperature=0.2,
        max_tokens=8192,
        timeout=60,
        json_mode=True,
        reasoning_effort=None,
    ):
        self.base_url = _validate_endpoint_url(base_url)
        self.model = model
        self.api_key = api_key
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.json_mode = bool(json_mode)
        self.reasoning_effort = reasoning_effort
        self.opener = urllib.request.build_opener(_NoRedirectHandler())

    def __call__(self, turn_context):
        endpoint = self.base_url if self.base_url.endswith("/chat/completions") else self.base_url + "/chat/completions"
        body = {
            "model": self.model,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "messages": [
                {"role": "system", "content": turn_context["system_prompt"]},
                {"role": "user", "content": turn_context["user_prompt"]},
                *(turn_context.get("extra_messages") or ()),
            ],
        }
        if self.json_mode:
            body["response_format"] = {"type": "json_object"}
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req_bytes = json.dumps(body).encode("utf-8")
        retryable_codes = (429, 500, 502, 503, 504)
        max_attempts = 3
        raw = None
        for attempt in range(1, max_attempts + 1):
            remaining = float(turn_context.get("remaining_seconds", self.timeout))
            timeout = max(1.0, min(self.timeout, remaining))
            req = urllib.request.Request(endpoint, data=req_bytes, headers=headers, method="POST")
            try:
                with self.opener.open(req, timeout=timeout) as resp:
                    raw = json.loads(resp.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as err:
                snippet = ""
                try:
                    snippet = err.read(240).decode("utf-8", "replace").strip()
                except Exception:
                    snippet = ""
                if err.code in retryable_codes and attempt < max_attempts and remaining > 3.0:
                    time.sleep(min(1.5 * attempt, max(0.1, remaining - 2.0)))
                    continue
                suffix = f":{snippet}" if snippet else ""
                raise RuntimeError(f"LLM_HTTP_ERROR:{err.code}{suffix}") from err
            except (http.client.HTTPException, ConnectionResetError, TimeoutError, socket.timeout, json.JSONDecodeError) as err:
                if attempt < max_attempts and remaining > 3.0:
                    time.sleep(min(1.5 * attempt, max(0.1, remaining - 2.0)))
                    continue
                raise RuntimeError(f"LLM_CONNECTION_ERROR:{err}") from err
            except urllib.error.URLError as err:
                if attempt < max_attempts and remaining > 3.0:
                    time.sleep(min(1.5 * attempt, max(0.1, remaining - 2.0)))
                    continue
                raise RuntimeError(f"LLM_CONNECTION_ERROR:{err.reason}") from err
        choices = raw.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise ValueError("LLM_EMPTY_CHOICES")
        content = (choices[0].get("message") or {}).get("content")
        if not isinstance(content, str) or not content.strip():
            finish_reason = choices[0].get("finish_reason") or "empty"
            raise ValueError(f"MODEL_OUTPUT_EMPTY_OR_TRUNCATED:{finish_reason}:keep_reasoning_concise")
        return {"raw_text": content, "usage": raw.get("usage")}


def _summarize_step_outcomes(steps_slice):
    return [
        {
            "turn": s.get("turn"),
            "op": (s.get("decision") or {}).get("operation"),
            "param": (s.get("decision") or {}).get("parameter"),
            "sec": (s.get("decision") or {}).get("secondary"),
            "status": s.get("status"),
            "reason": s.get("reason") or (s.get("receipt") or {}).get("code"),
        }
        for s in steps_slice
    ]


def build_watch_record(event, message, new_steps, stop_code, *, latency_ms=None, after_state=None):
    """Build a structured watch telemetry record from one closed-loop turn."""
    digest = event.get("digest") or {}
    meta = digest.get("meta") or {}
    domains = digest.get("domains") or {}
    bot = domains.get("bot_strategy") or {}
    pol = domains.get("politics") or {}
    mil = domains.get("military") or {}
    con = domains.get("construction") or {}
    prd = domains.get("production") or {}
    date_obj = meta.get("date") or {}
    date_str = date_obj.get("raw") or f"{date_obj.get('year')}-{date_obj.get('month')}-{date_obj.get('day')}"
    if "stop" in message:
        actions = [{"operation": "stop", "reason": message.get("stop")}]
    elif "batch" in message:
        actions = message.get("batch") or []
    else:
        actions = [message.get("decision") or {}]
    outcomes = _summarize_step_outcomes(new_steps)
    after_date = ((after_state or {}).get("snapshot") or {}).get("state", {}).get("date", {}).get("raw")
    return {
        "turn": event.get("turn"),
        "date": date_str,
        "after_date": after_date,
        "tag": (meta.get("country") or {}).get("tag") or bot.get("country"),
        "phase": bot.get("phase"),
        "at_war": bool(mil.get("at_war") or (mil.get("war_context") or {}).get("at_war")),
        "pp": pol.get("pp"),
        "civ_free": con.get("civ_free"),
        "mil_free": prd.get("mil_free"),
        "units": mil.get("unit_count"),
        "armies": len((mil.get("armies") or {}).get("targets") or []) if isinstance(mil.get("armies"), dict) else len(mil.get("armies") or []),
        "bot_advice": {
            "focus": (bot.get("focus_priority") or [{}])[0].get("name") if bot.get("focus_priority") else None,
            "econ": (bot.get("economy") or {}).get("queue_building"),
            "next_step": (bot.get("military") or {}).get("next_step"),
        },
        "actions": [
            {
                "operation": a.get("operation"),
                "parameter": a.get("parameter"),
                "secondary": a.get("secondary"),
                "unit": a.get("unit"),
                "reason": a.get("reason"),
            }
            for a in actions
        ],
        "outcomes": outcomes,
        "stop_code": stop_code,
        "latency_ms": latency_ms,
    }


def format_watch_banner(rec):
    """Render one watch telemetry record into concise live-view text."""
    act_parts = []
    for a in rec.get("actions") or []:
        op = a.get("operation")
        if op == "stop":
            act_parts.append(f"stop({a.get('reason')})")
        else:
            unit = f"@{str(a.get('unit'))[-4:]}" if a.get("unit") else ""
            act_parts.append(f"{op}({a.get('parameter')},{a.get('secondary')}{unit})")
    first_reason = ((rec.get("actions") or [{}])[0].get("reason") or "")[:120]
    bot = rec.get("bot_advice") or {}
    bot_bits = [f"{k}={v}" for k, v in bot.items() if v]
    outcomes = rec.get("outcomes") or []
    ok_cnt = sum(1 for o in outcomes if o.get("status") != "locally_rejected")
    rej = next((o.get("reason") for o in outcomes if o.get("status") == "locally_rejected"), None)
    lines = [
        f"[Turn {int(rec.get('turn') or 0):03d} | {rec.get('date')} | {rec.get('tag')} | {rec.get('phase')} | war={rec.get('at_war')}] "
        f"PP={rec.get('pp')} civ={rec.get('civ_free')} mil={rec.get('mil_free')} units={rec.get('units')} armies={rec.get('armies')}",
    ]
    if bot_bits:
        lines.append("  BotAdvisor: " + ", ".join(bot_bits))
    lines.append(f"  LLM: {', '.join(act_parts)} | {first_reason}")
    tail = f"  Result: dispatched={ok_cnt}/{len(outcomes)}"
    if rec.get("after_date") and rec.get("after_date") != rec.get("date"):
        tail += f" -> {rec.get('after_date')}"
    if rej:
        tail += f" | REJECTED={rej}"
    if rec.get("stop_code"):
        tail += f" | STOP={rec.get('stop_code')}"
    lines.append(tail)
    return "\n".join(lines)


def run_llm_session(
    host,
    pid,
    output,
    decide_fn,
    *,
    goal=None,
    max_actions=24,
    max_hours=720,
    max_seconds=600,
    allow_campaign_load=False,
    max_format_retries=6,
    session_cls=None,
    user_watch=False,
    watch_stream=None,
):
    """Run a bounded closed-loop LLM gameplay session using digest + batching + recovery."""
    cls = session_cls or recoverable.RecoverablePlayerSession
    session = cls(
        host,
        pid,
        output,
        max_actions=max_actions,
        max_hours=max_hours,
        max_seconds=max_seconds,
        allow_campaign_load=allow_campaign_load,
        emit="digest",
    )
    system_prompt = build_system_prompt(goal)
    transcript_path = session.output / "llm-transcript.jsonl"
    watch_jsonl_path = session.output / "watch-feed.jsonl"
    watch_log_path = session.output / "watch-feed.log"
    stream = watch_stream if watch_stream is not None else (sys.stdout if user_watch else None)
    history = []
    reason = "UNKNOWN"
    if isinstance(getattr(session, "state", None), dict):
        plan_init = strategic_planner.ensure_strategic_plan(session.state)
        if isinstance(getattr(session, "record", None), dict):
            session.record["strategic_plan"] = plan_init
    try:
        while True:
            event = session.event()
            inspection_payload = None
            plan_status_payload = None
            format_error = None
            last_bad_reply = None
            inspections_used = 0
            plan_updates_used = 0
            format_retries = 0
            stop_code = None
            while True:
                if session.deadline is not None and time.monotonic() >= session.deadline:
                    reason = "WALL_BUDGET_EXHAUSTED"
                    break
                remaining_secs = 3600.0 if session.deadline is None else max(0.1, session.deadline - time.monotonic())
                extra_messages = None
                if format_error is not None and last_bad_reply:
                    extra_messages = [
                        {"role": "assistant", "content": last_bad_reply[:2000]},
                        {
                            "role": "user",
                            "content": f"Your previous JSON was rejected ({format_error}). Fix ONLY this violation and output ONE valid JSON object.",
                        },
                    ]
                turn_context = {
                    "turn": event["turn"],
                    "event": event,
                    "system_prompt": system_prompt,
                    "user_prompt": build_turn_prompt(
                        event,
                        history=history,
                        inspection=inspection_payload,
                        plan_status=plan_status_payload,
                        format_error=format_error,
                    ),
                    "remaining_seconds": remaining_secs,
                    **({"extra_messages": extra_messages} if extra_messages is not None else {}),
                }
                t0 = time.monotonic()
                usage = None
                raw_reply = None
                try:
                    reply = decide_fn(turn_context)
                    latency_ms = round((time.monotonic() - t0) * 1000)
                    usage = reply.get("usage") if isinstance(reply, dict) and "raw_text" in reply else None
                    raw_reply = reply["raw_text"] if isinstance(reply, dict) and "raw_text" in reply else reply
                    parsed = extract_json_object(raw_reply)
                    if "inspect" in parsed and isinstance(parsed["inspect"], dict) and set(parsed) <= {"turn", "inspect"}:
                        if parsed.get("turn") != event["turn"]:
                            raise ValueError("TURN_MISMATCH")
                        if inspections_used >= MAX_INSPECTIONS_PER_TURN:
                            raise ValueError("INSPECTION_LIMIT_EXCEEDED")
                        req = parsed["inspect"]
                        domain = req.get("domain")
                        if domain not in ALL_SECTIONS and domain not in session.state:
                            raise ValueError("UNKNOWN_INSPECT_DOMAIN:" + str(domain))
                        inspection_payload = extract_domain_detail(session.state, domain, filter_id=req.get("filter_id"))
                        inspections_used += 1
                        format_error = None
                        last_bad_reply = None
                        _append_jsonl(transcript_path, {
                            "turn": event["turn"], "mode": "inspect", "domain": domain,
                            "latency_ms": latency_ms, "usage": usage,
                        })
                        continue
                    if "plan" in parsed and isinstance(parsed["plan"], dict) and set(parsed) <= {"turn", "plan"}:
                        if parsed.get("turn") != event["turn"]:
                            raise ValueError("TURN_MISMATCH")
                        if plan_updates_used >= MAX_PLAN_UPDATES_PER_TURN:
                            raise ValueError("PLAN_UPDATE_LIMIT_EXCEEDED")
                        preq = parsed["plan"]
                        updated_plan = strategic_planner.update_strategic_plan(
                            session.state,
                            overall_strategy=preq.get("overall_strategy"),
                            focus_roadmap=preq.get("focus_roadmap"),
                            research_priorities=preq.get("research_priorities"),
                            pp_spending_plan=preq.get("pp_spending_plan"),
                            doctrine_and_template_plan=preq.get("doctrine_and_template_plan"),
                            industrial_plan=preq.get("industrial_plan"),
                            military_and_frontline_plan=preq.get("military_and_frontline_plan"),
                            diplomacy_and_war_plan=preq.get("diplomacy_and_war_plan"),
                            war_plan=preq.get("war_plan"),
                            pp_triggers=preq.get("pp_triggers"),
                            custom_interval_days=preq.get("custom_interval_days"),
                            custom_next_review_date=preq.get("custom_next_review_date"),
                            review_scope=preq.get("review_scope", "auto"),
                        )
                        if isinstance(getattr(session, "record", None), dict):
                            session.record["strategic_plan"] = updated_plan
                        if hasattr(session, "persist"):
                            session.persist()
                        plan_status_payload = strategic_planner.evaluate_plan_schedules(session.state)
                        event = session.event()
                        plan_updates_used += 1
                        format_error = None
                        last_bad_reply = None
                        _append_jsonl(transcript_path, {
                            "turn": event["turn"], "mode": "plan", "revision": updated_plan.get("revision"),
                            "latency_ms": latency_ms, "usage": usage,
                        })
                        continue
                    message = normalize_model_message(session.state, parsed)
                    _validate_turn_message_context(event, message, allow_campaign_load=allow_campaign_load)
                except ValueError as err:
                    latency_ms = round((time.monotonic() - t0) * 1000)
                    if format_retries >= max_format_retries:
                        raise
                    format_retries += 1
                    format_error = str(err)
                    if isinstance(raw_reply, str):
                        last_bad_reply = raw_reply
                    elif raw_reply is not None:
                        last_bad_reply = json.dumps(raw_reply, ensure_ascii=False)
                    else:
                        last_bad_reply = None
                    _append_jsonl(transcript_path, {
                        "turn": event["turn"], "mode": "format_retry", "error": format_error,
                        "latency_ms": latency_ms, "usage": usage,
                    })
                    continue
                steps_before = len(session.record["steps"])
                (session.output / ("model-input-%04d.txt" % event["turn"])).write_text(
                    json.dumps(message, ensure_ascii=False), encoding="utf-8",
                )
                stop_code = session.step(message)
                if not stop_code and strategic_planner.detect_country_defeat(session.state):
                    stop_code = "CAPITULATED"
                new_steps = session.record["steps"][steps_before:]
                history.extend(_summarize_step_outcomes(new_steps))
                watch_rec = build_watch_record(
                    event, message, new_steps, stop_code,
                    latency_ms=latency_ms, after_state=session.state,
                )
                _append_jsonl(watch_jsonl_path, watch_rec)
                banner = format_watch_banner(watch_rec)
                with watch_log_path.open("a", encoding="utf-8") as wfh:
                    wfh.write(banner + "\n")
                if stream is not None:
                    stream.write(banner + "\n")
                    stream.flush()
                _append_jsonl(transcript_path, {
                    "turn": event["turn"],
                    "digest_bytes": len(turn_context["user_prompt"].encode("utf-8")),
                    "latency_ms": latency_ms,
                    "usage": usage,
                    "dispatched_count": len(new_steps),
                    "stop_code": stop_code,
                })
                if stop_code:
                    reason = stop_code
                break
            if stop_code or reason == "WALL_BUDGET_EXHAUSTED":
                break
    except (Exception, KeyboardInterrupt) as error:
        reason = "ERROR:" + str(error)
    summary = session.finish(reason)
    return summary


def _append_jsonl(path, obj):
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(obj, ensure_ascii=False) + "\n")


def main():
    p = argparse.ArgumentParser(description="Closed-loop LLM session runner over structured HOI4 digests")
    p.add_argument("--host", type=Path, required=True)
    p.add_argument("--pid", type=int, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--base-url", default=os.environ.get("HOI4_LLM_BASE_URL", "http://127.0.0.1:8000/v1"))
    p.add_argument("--model", required=True)
    p.add_argument("--api-key-env", default="OPENAI_API_KEY")
    p.add_argument("--goal")
    p.add_argument("--max-actions", type=int, default=None)
    p.add_argument("--max-hours", type=int, default=None)
    p.add_argument("--max-seconds", type=int, default=None)
    p.add_argument("--decision-timeout", type=int, default=60)
    p.add_argument("--max-tokens", type=int, default=8192)
    p.add_argument("--reasoning-effort", help="Optional reasoning_effort hint for OpenAI-compatible reasoning models")
    p.add_argument("--no-json-mode", action="store_true", help="Omit OpenAI response_format for servers without JSON mode")
    p.add_argument("--allow-campaign-load", action="store_true")
    p.add_argument("--user-watch", action="store_true", help="Stream live human-readable LLM & Paradox bot telemetry to stdout")
    args = p.parse_args()
    api_key = os.environ.get(args.api_key_env) if args.api_key_env else None
    client = OpenAICompatibleClient(
        args.base_url, args.model, api_key=api_key, max_tokens=args.max_tokens,
        timeout=args.decision_timeout, json_mode=not args.no_json_mode, reasoning_effort=args.reasoning_effort,
    )
    result = run_llm_session(
        args.host,
        args.pid,
        args.output,
        client,
        goal=args.goal,
        max_actions=args.max_actions,
        max_hours=args.max_hours,
        max_seconds=args.max_seconds,
        allow_campaign_load=args.allow_campaign_load,
        user_watch=args.user_watch,
    )
    print(json.dumps(result, ensure_ascii=False))
    ok_reasons = (
        "EVENT_REQUIRED", "ATTENTION_REQUIRED", "PEACE_REQUIRED", "MODEL_STOP",
        "ACTION_BUDGET_EXHAUSTED", "GAME_HOUR_BUDGET_EXHAUSTED", "WALL_BUDGET_EXHAUSTED",
    )
    return 0 if result.get("reason") in ok_reasons and result.get("paused_confirmed") else 1


if __name__ == "__main__":
    raise SystemExit(main())

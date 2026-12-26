"""Declarative MCP tool, resource, and prompt schemas + prompt renderer for HOI4-Agent-Bridge."""

from __future__ import annotations

import batch_helpers
import briefing
import campaign_memory
import hoi4_calculators
import mcp_macros
import plan_guard
from state_digest import ALL_SECTIONS
import theater_map

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "hoi4-agent-bridge", "version": "1.2.0"}

_SOLO_ONLY_OPS = sorted(batch_helpers.REQUIRES_INITIAL_REVISION_OPERATIONS & batch_helpers.TERMINAL_BATCH_OPERATIONS)
_INDEX0_ONLY_OPS = sorted(batch_helpers.REQUIRES_INITIAL_REVISION_OPERATIONS - batch_helpers.TERMINAL_BATCH_OPERATIONS)
_TERMINAL_ONLY_OPS = sorted(batch_helpers.TERMINAL_BATCH_OPERATIONS - batch_helpers.REQUIRES_INITIAL_REVISION_OPERATIONS - {"campaign.load"})
_DIVISION_SPEC = {
    "type": "object",
    "description": (
        "Use the quote_id string from a preceding military.division_options on this exact unit. "
        "For military.unit_rename pass name (1..96 UTF-8 bytes, no control codes or edge whitespace). "
        "For military.award_medal copy entry, medal and key and set max_cost_raw to the approved ceiling "
        "in raw political power units (100000 per point). Re-query after any change, never auto-retry."
    ),
    "properties": {
        "quote_id": {"type": "string", "pattern": "^[1-9][0-9]{0,19}$"},
        "name": {"type": "string", "minLength": 1, "maxLength": 96},
        "entry": {"type": "integer", "minimum": 1, "maximum": 4096},
        "medal": {"type": "integer", "minimum": 1, "maximum": 4096},
        "key": {"type": "string", "pattern": "^[a-zA-Z0-9_.-]+$"},
        "max_cost_raw": {"type": "integer", "minimum": 0, "maximum": 1000000000000},
    },
    "required": ["quote_id"],
    "additionalProperties": False,
}
_AUTO_QUOTE_SPECS = {
    "decisions.select": {
        "quote_op": "decisions.describe",
        "state_key": "decision_details",
        "target_mode": "param",
        "target_field": "decision_id",
    },
    "air.assign_region": {
        "quote_op": "air.region_options",
        "state_key": "air_region_options",
        "target_mode": "unit",
        "target_field": "wing_id",
    },
    "navy.add_fleet_region": {
        "quote_op": "navy.fleet_region_options",
        "state_key": "navy_region_options",
        "target_mode": "unit",
        "target_field": "fleet_id",
    },
    "diplomacy.justify_state": {
        "quote_op": "diplomacy.justification_options",
        "state_key": "war_justification_options",
        "target_mode": "param",
        "target_field": "target_country_id",
    },
    "diplomacy.declare_war": {
        "quote_op": "diplomacy.declaration_options",
        "state_key": "declaration_options",
        "target_mode": "param",
        "target_field": "target_country_id",
    },
    "military.army_leader_assign": {
        "quote_op": "military.army_leader_options",
        "state_key": "army_leader_options",
        "target_mode": "param",
        "target_field": "army_index",
    },
    "military.frontline_create": {
        "quote_op": "military.frontline_options",
        "state_key": "frontline_options",
        "target_mode": "param",
        "target_field": "army_index",
    },
    "military.offensive_create": {
        "quote_op": "military.offensive_options",
        "state_key": "offensive_options",
        "target_mode": "param",
        "target_field": "army_index",
    },
    "military.offensive_create_selected": {
        "quote_op": "military.offensive_options",
        "state_key": "offensive_options",
        "target_mode": "param",
        "target_field": "army_index",
    },
    "military.move": {
        "quote_op": "military.order_options",
        "state_key": "ordinary_order_options",
        "target_mode": "unit",
        "target_field": "unit",
    },
    "military.attack": {
        "quote_op": "military.order_options",
        "state_key": "ordinary_order_options",
        "target_mode": "unit",
        "target_field": "unit",
    },
}
_INSPECT_DOMAIN_ALIASES = {
    "units": ("military", "units"),
    "armies": ("military", "armies"),
    "frontlines": ("military", "frontlines"),
    "map": ("military", "frontlines"),
    "diplomacy": ("world", None),
    "market": ("politics", "market"),
    "designer": ("production", "designer"),
    "occupation": ("politics", "occupation"),
    "intelligence": ("politics", "intelligence"),
    "intel": ("politics", "intelligence"),
    "mio_traits": ("production", "mio_traits"),
    "bop": ("politics", "balance_of_power"),
    "balance_of_power": ("politics", "balance_of_power"),
    "autonomy": ("politics", "autonomy"),
    "subjects": ("politics", "autonomy"),
    "cryptology": ("politics", "intelligence"),
}
_TOOL_NAME_SUGGESTIONS = {
    "hoi4_observe": "hoi4_observe_digest",
    "hoi4_status": "hoi4_observe_digest",
    "hoi4_digest": "hoi4_observe_digest",
    "hoi4_inspect": "hoi4_inspect_domain",
    "hoi4_advance": "hoi4_act (with operation='time.wait', days=...)",
    "hoi4_wait": "hoi4_act (with operation='time.wait', days=...)",
    "hoi4_calc": "hoi4_calculate",
    "hoi4_batch": "hoi4_act_batch",
}
_BATCH_QUOTE_DEPS = {
    **{op: spec["quote_op"] for op, spec in _AUTO_QUOTE_SPECS.items()},
    "military.frontline_create": "military.frontline_options",
    "military.offensive_create": "military.offensive_options",
    "military.offensive_create_selected": "military.offensive_options",
    "military.move": "military.order_options",
    "military.attack": "military.order_options",
}
_QUOTE_DEPENDENT_ERRORS = frozenset({
    "FRONTLINE_OPTIONS_REQUIRED_OR_STALE",
    "OFFENSIVE_OPTIONS_REQUIRED_OR_STALE",
    "ARMY_LEADER_OPTIONS_REQUIRED_OR_STALE",
    "DECISION_DESCRIPTION_REQUIRED_OR_STALE_OR_INELIGIBLE",
    "AIR_REGION_OPTIONS_REQUIRED_OR_STALE",
    "NAVY_REGION_OPTIONS_REQUIRED_OR_STALE",
    "DECLARATION_QUOTE_REQUIRED_OR_STALE_OR_INELIGIBLE",
    "WAR_JUSTIFICATION_OPTIONS_REQUIRED_OR_STALE_OR_INELIGIBLE",
    "ORDER_OPTIONS_REQUIRED_OR_STALE_OR_WRONG_UNIT",
})
_PLAN_UPDATE_FIELDS = (
    "play_mode",
    "deadline_date",
    "deadline_milestones",
    "overall_strategy",
    "focus_roadmap",
    "focus_queue",
    "research_priorities",
    "pp_spending_plan",
    "pp_triggers",
    "doctrine_and_template_plan",
    "industrial_plan",
    "military_and_frontline_plan",
    "diplomacy_and_war_plan",
    "war_plan",
    "guarded_states",
    "lure_states",
    "custom_interval_days",
    "custom_next_review_date",
)

TOOL_SPECS = [
    {
        "name": "hoi4_launch_test_game",
        "description": (
            "Stage a fresh isolated singleplayer HOI4 instance under test/reports/, "
            "launch it paused, and open an active RecoverablePlayerSession with a slim initial digest (~5 KB). "
            "Fails if any hoi4.exe process is already running or if run_dir exists."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "run_dir": {"type": "string", "description": "Fresh subdirectory path under test/reports/"},
                "tag": {"type": "string", "default": "GER", "description": "Starting country tag (e.g. GER, SOV, USA)"},
                "game_dir": {"type": "string", "description": "Optional base HOI4 installation directory"},
                "carrier_build": {"type": "boolean", "default": True},
                "hidden_desktop": {"type": "boolean", "default": False, "description": "Launch on a separate, non-interactive Windows desktop."},
                "nosound": {"type": "boolean", "default": False, "description": "Mute all private audio settings and launch with -nosound."},
                "ready_timeout": {"type": "number", "default": 120.0},
                "max_actions": {"type": ["integer", "null"], "default": None, "minimum": 1, "maximum": 1000000},
                "max_hours": {"type": ["integer", "null"], "default": None, "minimum": 1, "maximum": 10000000},
                "max_seconds": {"type": ["integer", "null"], "default": None, "minimum": 1, "maximum": 8640000},
                "allow_campaign_load": {"type": "boolean", "default": False},
                "guard_mode": {
                    "type": "string",
                    "enum": ["advisory", "guided"],
                    "default": "advisory",
                    "description": "Guard mode: 'advisory' (default; only pending events & capitulation block time.wait, strategic/calculator guidance emits non-blocking staff_notes) or 'guided' (opt-in strict setup/briefing/plan gates).",
                },
            },
            "required": ["run_dir"],
        },
    },
    {
        "name": "hoi4_attach_session",
        "description": (
            "Attach a RecoverablePlayerSession to an already-running singleplayer HOI4 instance "
            "(auto-attaches to `hoi4mcpagent/bridge.cfg` / `test/reports/real_host` when `host` is omitted or `'auto'`/`'real'`, "
            "or a private staged host directory) and return a slim initial digest + opening world intel + briefing. "
            "Defaults to guard_mode='advisory' (pass guard_mode='guided' for strict pre-wait setup/plan gates). "
            "See docs/agent-play-guide.md for attach setup and singleplayer/live-deploy rules."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "host": {
                    "type": ["string", "null"],
                    "description": "Host directory path (optional; omit or pass 'auto'/'real' to use test/reports/real_host)",
                },
                "pid": {
                    "type": ["integer", "null"],
                    "description": "Target running hoi4.exe PID (optional; auto-detects when exactly one hoi4.exe is running)",
                },
                "output_dir": {
                    "type": ["string", "null"],
                    "description": "Fresh session output report directory (optional; auto-creates under test/reports/real_sessions/)",
                },
                "max_actions": {"type": ["integer", "null"], "default": None, "minimum": 1, "maximum": 1000000},
                "max_hours": {"type": ["integer", "null"], "default": None, "minimum": 1, "maximum": 10000000},
                "max_seconds": {"type": ["integer", "null"], "default": None, "minimum": 1, "maximum": 8640000},
                "allow_campaign_load": {"type": "boolean", "default": False},
                "guard_mode": {
                    "type": "string",
                    "enum": ["advisory", "guided"],
                    "default": "advisory",
                    "description": "Guard mode: 'advisory' (default) or 'guided' (opt-in strict gates).",
                },
            },
            "required": [],
        },
    },
    {
        "name": "hoi4_observe_digest",
        "description": (
            "Return the structured digest (digest_version='1.2': meta, alerts, delta/diff, loop_intervention, and memory_summary) "
            "without spending any action budget. detail='slim' (~3-5 KB, omits unchanged allowed_operations after first turn), "
            "detail='delta' (~0.5-1 KB ultra-compact meta/alerts/diff without domains), or detail='full' (all static tables). "
            "Pass full_refresh=true to run a fresh live capture from HOI4 (resyncs stale session world/action_revision "
            "without resetting budgets AND preserves valid cached_options when world/action_revision still match)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "max_candidates": {"type": "integer", "default": 16, "minimum": 1, "maximum": 128},
                "full_refresh": {
                    "type": "boolean",
                    "default": False,
                    "description": (
                        "When true, executes session.refresh_full() to capture live HOI4 state (recovering from "
                        "OBSERVATION_STALE_NO_RESEND without resetting turn or budgets while preserving matching-revision "
                        "cached_options) and returns non-delta sections."
                    ),
                },
                "detail": {
                    "type": "string",
                    "enum": ["slim", "delta", "full"],
                    "default": "slim",
                    "description": "Digest verbosity: 'slim' (~3-5 KB, default), 'delta' (~0.5-1 KB alerts+diff only), or 'full' (all static tables).",
                },
            },
        },
    },
    {
        "name": "hoi4_inspect_domain",
        "description": (
            "Bounded read-only drill-down (~1-8 KB) into one domain from the active session state "
            f"({', '.join(ALL_SECTIONS)}) without spending actions. "
            "Supports subtopic filter_id values: "
            "focus=('tree','tree:<page>','all' for the ENTIRE country National Focus Tree, 'branch:<root_or_shortcut>', or focus key/id/keyword for ancestor_path, rewards, and native description/tooltip via focus.describe), "
            "military=('theater_map' or 'theater_map:<auto|war|homeland|all>' for pure-text 2D ASCII map + quadrant balance, 'frontlines'/'gaps' for ordered province chains & 漏防 & logistics overload/refill, 'map_graph', 'borders[:TAG]', 'enclaves', 'path[:_own]:<src>:<dst>', 'template_calc[:role]', 'province:<id>', 'state:<id_or_name>', 'commanders','templates','armies','units','units:page:<N>','units:unassigned','units:moving','units:no_order','units:army:<idx>','air','navy','supply_nodes', or unit/army ID), "
            "politics=('advisors','ideas','doctrines','decisions','laws','diplomacy','targets','market','occupation','intelligence','balance_of_power','autonomy', or tag/id), "
            "world=('summary','majors','secondaries','all','<TAG>' for runtime ideology/faction/spirits/modifiers/researched techs + opening baseline), "
            "research=('special_projects' or tech id/name), production=('mios','mio_traits','designer','designer:tank|air|navy','choices','trade', or line/eq)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "domain": {"type": "string", "enum": list(ALL_SECTIONS)},
                "filter_id": {"type": "string", "description": "Optional subtopic name or id/tag/keyword filter"},
                "detail": {"type": "string", "enum": ["compact", "raw"], "default": "compact"},
            },
            "required": ["domain"],
        },
    },
    {
        "name": "hoi4_plan",
        "description": (
            "Read or update the dual-cadence Global Strategic Plan without spending any action budget. "
            "Maintains two independent, non-conflicting schedules: (1) mandatory opening global audit + default "
            "6-month (180-day) comprehensive global planning review, and (2) an optional LLM-defined custom "
            "review cadence (custom_interval_days and/or custom_next_review_date) that coexists alongside "
            "the default 6-month schedule without resetting or delaying it."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["get", "update"],
                    "description": "Defaults to 'update' if any plan or schedule field is provided, otherwise 'get'.",
                },
                "play_mode": {
                    "type": "string",
                    "enum": ["competitive_master", "feature_test"],
                    "description": "User-confirmed play objective before unpausing: 'competitive_master' (default top-level player optimizing/speedrunning the game) or 'feature_test' (systematic feature-coverage testing; TODO: future large-mod auto-testing).",
                },
                "deadline_date": {
                    "type": "string",
                    "description": "Optional user-agreed YYYY-MM-DD deadline (or '' to clear). Treated STRICTLY as a deadline to maximize results BEFORE, NEVER as a clock-running goal.",
                },
                "deadline_milestones": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 12,
                    "description": "User-confirmed minimum concrete deliverables to achieve BEFORE deadline_date (e.g. ['Anschluss done', '70+ equipped divisions', 'Zero severe resource deficits']).",
                },
                "overall_strategy": {"type": "string", "description": "High-level grand strategy & next 6-month objectives"},
                "focus_roadmap": {"type": "array", "items": {"type": "string"}, "description": "Ordered National Focus keys/names"},
                "focus_queue": {
                    "type": "array",
                    "items": {"type": "string"},
                    "maxItems": 16,
                    "description": "Optional auto-advance National Focus queue: when the active focus completes during time.wait, the head focus is automatically selected via focus.select if selectable_now=true and waiting seamlessly resumes.",
                },
                "research_priorities": {"type": "array", "items": {"type": "string"}, "description": "Ordered tech priorities"},
                "pp_spending_plan": {"type": "string", "description": "Political Power spending sequence: laws -> political/military advisors -> industrial/design concerns -> ~50 PP justification reserve (avoid hoarding PP)"},
                "pp_triggers": {
                    "type": "array",
                    "description": "Optional Political Power thresholds causing time.wait to auto-cap & pause cleanly when reached (int threshold or {threshold, label, once}).",
                    "items": {"type": ["integer", "object"]},
                },
                "doctrine_and_template_plan": {"type": "string", "description": "Officer Corps grand/sub-doctrines and division template evolution plan"},
                "industrial_plan": {"type": "string", "description": "Civ->Mil transition timing, factory targets, and trade plan"},
                "military_and_frontline_plan": {"type": "string", "description": "Templates, army counts, frontline coverage, and anti-gap plan"},
                "diplomacy_and_war_plan": {"type": "string", "description": "War timing, why each war, alliance roadmap (prose)"},
                "war_plan": {
                    "type": "array",
                    "maxItems": 8,
                    "description": (
                        "Structured planned wars. In opt-in guard_mode='guided', diplomacy.justify_state requires an entry "
                        "with casus_belli='justify' and diplomacy.declare_war requires an entry for the target "
                        "(PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE); in default guard_mode='advisory', mismatches emit "
                        "non-blocking staff_notes. Prefer focus-granted wargoals over manual justification."
                    ),
                    "items": {
                        "type": "object",
                        "properties": {
                            "target_tag": {"type": "string"},
                            "casus_belli": {"type": "string", "enum": list(plan_guard.WAR_CASUS_BELLI_KINDS)},
                            "focus_key": {"type": "string", "description": "Required when casus_belli='focus'"},
                            "expected_enemies": {"type": "array", "items": {"type": "string"}, "description": "Tags expected to join against you (guarantors, faction members); [] if none"},
                            "not_before": {"type": "string", "description": "Optional YYYY-MM-DD"},
                            "rationale": {"type": "string"},
                        },
                        "required": ["target_tag", "casus_belli", "expected_enemies"],
                    },
                },
                "custom_interval_days": {
                    "type": "integer",
                    "description": "Optional LLM-chosen recurring review interval in game days (7..720, or 0 to clear); coexists independently with the default 180-day schedule.",
                },
                "custom_next_review_date": {
                    "type": "string",
                    "description": "Optional one-shot YYYY-MM-DD game date for a custom strategic checkpoint (or '' to clear); coexists with default 180-day schedule.",
                },
                "guarded_states": {
                    "type": "array",
                    "items": {"type": ["integer", "string"]},
                    "description": (
                        "Optional monthly (30-day) or proactive list of state IDs or localized state names to defend in full. "
                        "During active war, ALL enemy-bordering frontline states are also auto-watched for territory loss UNLESS explicitly listed in `lure_states`. "
                        "Validation rule (Berlin->Moscow): non-core states must form a contiguous chain anchored from homeland cores "
                        "without skipping intermediate states; disconnected player core states are kept (exempt), while "
                        "disconnected non-core states are automatically dropped. Inspect choices via hoi4_inspect_domain('military', 'defense')."
                    ),
                },
                "lure_states": {
                    "type": "array",
                    "items": {"type": ["integer", "string"]},
                    "description": (
                        "Optional elastic-defense / lure-and-snipe ('引蛇出洞') list of state IDs or names intentionally left open "
                        "behind a concave fallback line to stretch and thin enemy divisions before counter-blitzing VPs. "
                        "Excluded from wartime territory_lost wait interruptions and unguarded_enemy_front alerts (pass [] to clear)."
                    ),
                },
                "review_scope": {
                    "type": "string",
                    "enum": ["auto", "global", "custom"],
                    "default": "auto",
                    "description": "'auto' advances due schedule(s); 'custom' updates only custom timer without resetting the 180-day schedule; 'global' resets the 180-day schedule.",
                },
            },
        },
    },
    {
        "name": "hoi4_briefing",
        "description": (
            "Read the half-month global briefing (auto-generated on the 1st/15th of each game month and on attach; "
            "Markdown + JSON under the run's briefings/ folder) without spending actions. "
            "section='summary' (~2 KB, embeds `optimal_dashboard` across all 25 pure-runtime calculators) clears unread briefing state "
            "(required before time.wait only in guard_mode='guided'); section='all' (~10 KB) gives the full country/plan view."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "section": {
                    "type": "string",
                    "enum": ["summary", "all"] + list(briefing.SECTION_ORDER),
                    "default": "summary",
                },
            },
        },
    },
    {
        "name": "hoi4_act",
        "description": (
            "Validate and execute ONE semantic HOI4 action against the active session, returning a compact <1.5 KB "
            "receipt (status, world, action_revision, date, alerts, diff, cached_options, and touched domain summary; "
            "if time.wait advances 0h due to an interruption, status='noop_blocked' with decoded blocked_by hints; "
            "world and action_revision are OPTIONAL and auto-filled from the live session snapshot). "
            "Key parameter rules: production.assign(parameter=line_index, secondary=NEW TOTAL factories 0..max_factories from loaded defines, vanilla 150; 0 DELETES the production line; REPLACES line.req, NEVER pass a delta); "
            "production.create(parameter=<int token from domains.production.equipment_choices where mil_supported=true & already_producing=false>, secondary=0); "
            "construction.queue(parameter=location_state_id, secondary=building_type); "
            "military.train(parameter=template_index, secondary=deployment_province_or_0, count=1..64, series=1..99|'infinite') queues N parallel divisions x M series cleanly in ONE row and auto-merges into an existing matching conveyor row (never stack 1/1 rows); "
            "military.leader_recruit(parameter=1, secondary=0) recruits a new General (CP cost) and returns army/commander updates; "
            "military.army_fill(parameter=army_index_or_0, secondary=max_divisions_to_add_or_0) fills free slots on existing eligible armies (respecting max_divisions; secondary=0 fills all free slots up to commander cap) before creating new ones; "
            "military.frontline_delete(army_index, order_id) deletes frontlines, area-defense orders (native_type=5), AND fallback lines (fallback=true); "
            "military.pull_reserve(unit=<id>, parameter=<optional_reserve_army_or_0>) safely cancels moving and moves/assigns an excess/frontline unit to reserve; "
            "diplomacy.call_ally(parameter=<ally_country_id>, secondary=<enemy_country_id>) calls an eligible ally into war (non-blocking CALLABLE_ALLIES_NOT_CALLED advisory note when uncalled); "
            "diplomacy.send_attache(parameter=<target_country_id_or_tag>, secondary=0|1|'send'|'recall'), "
            "diplomacy.request_market_access(parameter=<target_country_id_or_tag>, secondary=0|1|'request'|'revoke'), "
            "diplomacy.request_lend_lease(parameter=<donor_country_id_or_tag>, secondary=0|'fuel'|<archetype_key_or_index>), "
            "market.purchase(parameter=<offer_index 1..256>, civs=<1..15>, amount=<units>) purchases equipment from live international market offers (auto_quote=true prefetches read-only market.observe when missing/stale); "
            "equipment.create_variant(parameter=0|1, designer_spec={type/base_variant, name, modules:{slot:mod}, upgrades:{upg:lvl}, mio, mark_obsolete, replace_lines}) validates and creates a live NSB/BBA/MTG equipment variant (parameter=1 runs native zero-XP preview; auto_quote=true prefetches read-only equipment.designer_observe); "
            "occupation.set_law(parameter=0|country_id_or_tag, secondary=law_index_or_key_or_0xffff), occupation.set_garrison_template(parameter=0|country_id_or_tag, secondary=template_index_or_name_or_0xffff); "
            "mio.unlock_trait(parameter=mio_index_or_key, secondary=trait_index_or_key); research.start_special_project(parameter=facility_id, secondary=project_index_or_key); "
            "intelligence.create_agency(), intelligence.upgrade_agency(parameter=upgrade_index_or_key), intelligence.recruit_operative(parameter=slot_index), intelligence.assign_operative_mission(unit=operative_hex16, mission=<name>, target=<state_or_tag>), intelligence.start_operation(intel_op_spec={op, target, auto_commence, auto_repeat, operatives}), intelligence.set_decryption(parameter=target_tag, secondary=1|0|'start'|'stop'), intelligence.activate_decryption(parameter=target_tag); "
            "politics.change_subject_autonomy(parameter=subject_tag, secondary=0|1|'lower'|'annex'|'raise'|'free'); "
            "For a single owned division use military.division_options(unit=hex16) first and read cached_options.division_options "
            "(name, quote_id, medal_options with eligible entries, medal keys, cost_raw and affordability). "
            "Then issue military.unit_rename(unit, division_spec={quote_id,name}) or "
            "military.award_medal(unit, division_spec={quote_id,entry,medal,key,max_cost_raw}) separately. "
            "These require parameter=secondary=0, a paused singleplayer game and the current quote, even when auto_quote=true. "
            "military.naval_invasion_create(parameter=army_index, secondary=origin_port_prov, invasion_spec={targets:[coastal_prov,...], floating_harbor:bool, units:[...]}), military.paradrop_create(parameter=army_index, secondary=origin_airbase_prov, invasion_spec={target:dest_prov, units:[...]}); "
            "air.mission_enable/disable(unit=wing_hex16, secondary=<bit_or_name: air_superiority|cas|interception|strategic_bomber|naval_bomber|paradrop|port_strike|attack_logistics|air_supply|recon|naval_patrol|...>); "
            "peace.select_take_state / peace.select_puppet / peace.select_action(parameter=option_index_or_0x10000|staged_index, secondary=0|stackable_name:'demilitarized_zone'|'war_reparation'|'resource_rights'|'dismantle_military_industry') / peace.pass() selects any BBA peace demand and stackables or passes a round; "
            "Plan-1 tactical/industrial/diplomacy ops: military.activate_ability(leader, 'force_attack'|'last_stand'|'staff_office_plan'|...), military.cancel_training(conveyor, line_plus1_or_0), military.template_duplicate(template), military.leader_learn_trait(leader, trait_key), production.swap_variant(line, variant), production.set_conversion(line, 1|0), production.create_naval(variant), production.assign_dockyards(line, 0..15), mio.set_policy(mio, policy|'clear'), navy.set_mission(unit, 0..9|'strike_force'|'convoy_raiding'|'naval_invasion_support'|...), navy.set_engagement(unit, 'never'|'low'|'medium'|'high'|'always'), navy.set_repair_mode(unit, 'low'|'high:split'), navy.refit_ship(unit, (ship_idx<<16)|variant_idx), air.deploy_wing(state_id, (count<<16)|variant_idx), air.rebase_wing(unit, state_id_or_0), air.disband_wing(unit), construction.queue_province(prov_id, 'naval_base'|'bunker'|'coastal_bunker'|'supply_node'|'land_facility'|'naval_facility'|'air_facility'|'nuclear_facility'), construction.build_railway(level_1_5, provinces=[...]), diplomacy.faction_action(tag_or_0, 'invite'|'join'|'leave'|'kick'|'create'|'dismantle'|'guarantee'|'nap'|'request_docking'|...), diplomacy.send_volunteers(tag, air_0_1, selected_units=[...]), diplomacy.recall_volunteers(tag), diplomacy.send_lend_lease(tag, send_ll_spec={mode, equipment/variant_index, amount}), market.sell(variant, price='low'|'normal'|'high'|'cancel'|'clear_all', amount=N), politics.release_nation(tag, 'puppet'|'free'|'return_territory'), intelligence.become_spymaster(); "
            "semantic string aliases are auto-resolved against live state catalogs (focus.select focus_key/title, research tech names, construction state & building names e.g. 'civ'/'mil', production equipment/lines, politics laws/advisors/ideas, decision keys, country tags e.g. 'POL', leader names e.g. 'Fu Zuoyi', peace country/state names, time.wait days/'14d'/'24h', area_defense_create presets e.g. 'ports_vp'); "
            "time.wait accepts >720h (or days/string duration) and auto-chunks cleanly up to budget; "
            "research.assign_scientist(parameter=facility_id, secondary=scientist_id_or_0); "
            "prerequisite *_options (declaration_options, justification_options, order_options, army_leader_options, frontline_options, offensive_options) "
            "and decisions.describe populate cached_options in the receipt (and auto_quote=true safely prefetches missing/stale quotes for decisions.select, air.assign_region, navy.add_fleet_region, diplomacy.justify_state, diplomacy.declare_war, military.army_leader_assign, military.frontline_create, military.offensive_create(_selected), military.move, and military.attack in both hoi4_act and hoi4_act_batch). "
            "Pass dry_run=true for zero-cost pre-flight semantic resolution, validation, and staff_notes preview without mutating state or spending budget. "
            "In guard_mode='guided' (opt-in), time.wait requires resolving idle_civ_factories, idle_mil_factories, and unassigned_divisions first, and PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE, WAR_DECLARATION_WITHOUT_FRONTLINE (which also respects fallback/area-defense lines), and neutral military.plan_enable (OFFENSIVE_TARGET_NOT_AT_WAR) enforce gates "
            "(in default guard_mode='advisory', only pending events and capitulation block time.wait while strategic/calculator/readiness notes attach to non-blocking `staff_notes`; pre-war offensive arrows are always allowed to build Planning Bonus); "
            "use attention_preset='combat_watch' ONLY before battles start (in_combat=0) and 'standard' while battles are active. "
            "If OBSERVATION_STALE_NO_RESEND occurs, the server safely auto-resyncs in-place (auto_resynced=true with refreshed world/action_revision, without resending) so you can directly re-issue your call (or call hoi4_observe_digest(full_refresh=true))."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "operation": {"type": "string", "description": "Operation name from digest.meta.allowed_operations"},
                "parameter": {"type": ["integer", "string"], "default": 0, "description": "Primary integer ID or semantic name/alias (focus key/title, state, equipment, law/advisor/idea, decision, country tag, template, or '14d'/'24h')"},
                "secondary": {"type": ["integer", "string"], "default": 0, "description": "Secondary integer parameter or semantic name/alias (building type e.g. 'civ'/'mil', tech name, state name, enemy tag, or area_defense preset 'ports_vp'); for production.assign pass NEW TOTAL factories (0..max_factories from defines; 0 deletes the line), NOT an increment"},
                "days": {"type": ["number", "integer"], "description": "Optional duration in days for time.wait/time.advance (converted to integer hours; mutually exclusive with non-zero parameter)"},
                "count": {"type": "integer", "minimum": 1, "maximum": 64, "description": "Optional parallel division lines (1..64; default 1) for military.train, packed cleanly into ONE conveyor row"},
                "series": {"type": ["integer", "string"], "description": "Optional training repeat cycles (1..99, or 0/'infinite' for endless) for military.train"},
                "focus_key": {"type": "string", "description": "Optional focus key string alias resolved cleanly for focus.select"},
                "civs": {"type": "integer", "minimum": 1, "maximum": 15, "description": "Optional civilian factories (1..15; default 3 if omitted) for market.purchase, packed into secondary"},
                "amount": {"type": "integer", "minimum": 1, "maximum": 16777215, "description": "Optional equipment unit amount (1..16777215) for market.purchase or market.sell, packed into secondary"},
                "price": {"type": ["string", "integer"], "description": "Optional price tier ('low'|'normal'|'high'|'cancel'|'clear_all') for market.sell, packed with amount into secondary"},
                "reason": {"type": "string", "default": "", "description": "Short rationale logged in trace (defaults to operation name if omitted)"},
                "unit": {"type": "string", "description": "16-hex unit ID required for unit-targeted military/air/navy operations"},
                "attention_preset": {"type": "string", "enum": ["standard", "combat_watch"], "description": "Only valid for time.wait/time.advance; cannot combine with explicit attention"},
                "attention": {"type": "object", "description": "Explicit attention config dict for time.wait"},
                "selected_units": {"type": "array", "items": {"type": "string"}, "description": "Unit ID list for military.offensive_create_selected or optional diplomacy.send_volunteers"},
                "provinces": {"type": "array", "items": {"type": "integer"}, "description": "Province ID list for military.fallback_create or construction.build_railway"},
                "states": {"type": "array", "items": {"type": ["integer", "string"]}, "description": "State IDs or names for military.area_defense_create (secondary bitmask or preset: 'ports_vp'=6, 'ports_coast_vp'=70)"},
                "division_spec": _DIVISION_SPEC,
                "designer_spec": {"type": "object", "description": "Structured variant spec for equipment.create_variant ({type/base_variant, name, modules:{slot:mod}, upgrades:{upg:lvl}, mio, mark_obsolete, replace_lines})"},
                "intel_op_spec": {"type": "object", "description": "Structured operation spec for intelligence.start_operation ({op, target, province, auto_commence, auto_repeat, operatives})"},
                "invasion_spec": {"type": "object", "description": "Structured spec for military.naval_invasion_create ({targets:[prov,...], floating_harbor:bool, units:[...]}) or military.paradrop_create ({target:prov, units:[...]})"},
                "send_ll_spec": {"type": "object", "description": "Structured spec for diplomacy.send_lend_lease ({mode:'once'|'monthly'|'monthly_pct'|'cancel', variant_index/equipment, amount})"},
                "mission": {"type": ["string", "integer"], "description": "Optional mission name/ID (0..8, e.g. 'build_intel_network', 'root_out_resistance', 'counter_intelligence') for intelligence.assign_operative_mission"},
                "target": {"type": ["string", "integer"], "description": "Optional target state ID/name or country ID/tag for intelligence.assign_operative_mission"},
                "world": {"type": "integer", "description": "Optional; auto-filled from current session snapshot world incarnation"},
                "action_revision": {"type": "integer", "description": "Optional; auto-filled from current session snapshot action_revision"},
                "dry_run": {"type": "boolean", "default": False, "description": "When true, run zero-cost pre-flight resolution, validation, and staff_notes preview without mutating state or spending budget"},
                "auto_quote": {"type": "boolean", "default": True, "description": "When true (and dry_run=false), safely prefetch missing/stale read-only *_options/decisions.describe quotes before executing dependent ops"},
                "auto_resolve_flavor_events": {"type": "boolean", "default": True, "description": "When true (default) on time.wait, automatically acknowledge single-selectable-option zero-effect flavor news events, dismiss non-interactive info popups (can_accept!=true), and auto-start the next queued focus from hoi4_plan.focus_queue before resuming remaining wait hours."},
                "return_mode": {"type": "string", "enum": ["compact", "digest"], "default": "compact"},
            },
            "required": ["operation"],
        },
    },
    {
        "name": "hoi4_act_batch",
        "description": (
            "Validate and execute 1..16 semantic actions in one MCP call, returning a compact <1.5 KB receipt "
            "and stopping immediately on any rejection, interruption, or stop_code (world and action_revision are "
            "OPTIONAL and auto-refreshed across chunks; duplicate events.dismiss_popup IDs are auto-coalesced). "
            "Supports semantic aliases (focus_key, days/'14d', state/building/tech/law/country names, 'ports_vp') "
            "and dry_run=true zero-cost pre-flight validation (marking quote-dependent follow-ups as depends_on_prior_step). "
            "MCP auto-partitions SOLO-ONLY / INDEX-0-ONLY / TERMINAL-ONLY operations AND *_options -> create/assign "
            "chains (e.g. [frontline_options(1,0), frontline_create(1,1)]) into sequential native chunks "
            "(Underlying native rules: "
            f"SOLO-ONLY: {', '.join(_SOLO_ONLY_OPS)}; "
            f"INDEX-0-ONLY: {', '.join(_INDEX0_ONLY_OPS)}; "
            f"TERMINAL-ONLY: {', '.join(_TERMINAL_ONLY_OPS)}; "
            "NEVER batch: campaign.load). "
            "For production.assign, secondary is the NEW TOTAL factories (0..max_factories from defines, NOT a delta; 0 deletes the line) and net increases cannot exceed mil_free."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "decisions": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 16,
                    "items": {
                        "type": "object",
                        "properties": {
                            "operation": {"type": "string"},
                            "parameter": {"type": ["integer", "string"], "default": 0},
                            "secondary": {"type": ["integer", "string"], "default": 0, "description": "For production.assign pass NEW TOTAL factories (0..max_factories from defines; 0 deletes the line), NOT a delta; accepts semantic aliases where supported"},
                            "days": {"type": ["number", "integer"], "description": "Optional duration in days for time.wait/time.advance"},
                            "count": {"type": "integer", "minimum": 1, "maximum": 64, "description": "Optional parallel division lines (1..64) for military.train"},
                            "series": {"type": ["integer", "string"], "description": "Optional repeat cycles (1..99 or 0/'infinite') for military.train"},
                            "focus_key": {"type": "string", "description": "Optional focus key string alias for focus.select"},
                            "civs": {"type": "integer", "minimum": 1, "maximum": 15, "description": "Optional civilian factories (1..15) for market.purchase"},
                            "amount": {"type": "integer", "minimum": 1, "maximum": 16777215, "description": "Optional equipment units (1..16777215) for market.purchase or market.sell"},
                            "price": {"type": ["string", "integer"]},
                            "reason": {"type": "string", "default": ""},
                            "unit": {"type": "string"},
                            "attention_preset": {"type": "string", "enum": ["standard", "combat_watch"]},
                            "attention": {"type": "object"},
                            "selected_units": {"type": "array", "items": {"type": "string"}},
                            "provinces": {"type": "array", "items": {"type": "integer"}},
                            "states": {"type": "array", "items": {"type": ["integer", "string"]}},
                            "division_spec": _DIVISION_SPEC,
                            "designer_spec": {"type": "object"},
                            "intel_op_spec": {"type": "object"},
                            "invasion_spec": {"type": "object"},
                            "send_ll_spec": {"type": "object"},
                            "mission": {"type": ["string", "integer"]},
                            "target": {"type": ["string", "integer"]},
                            "world": {"type": "integer"},
                            "action_revision": {"type": "integer"},
                        },
                        "required": ["operation"],
                    },
                },
                "dry_run": {"type": "boolean", "default": False, "description": "When true, run zero-cost pre-flight resolution, validation, and staff_notes preview without mutating state or spending budget"},
                "auto_quote": {"type": "boolean", "default": True, "description": "When true (and dry_run=false), safely prefetch missing/stale read-only *_options/decisions.describe/market.observe quotes before dependent batch ops (including military.move/attack)"},
                "auto_resolve_flavor_events": {"type": "boolean", "default": True, "description": "When true (default) on time.wait steps in batch, auto-acknowledge single-option zero-effect flavor news, dismiss non-interactive info popups, and advance hoi4_plan.focus_queue without pausing."},
                "return_mode": {"type": "string", "enum": ["compact", "digest"], "default": "compact"},
            },
            "required": ["decisions"],
        },
    },
    {
        "name": "hoi4_memory",
        "description": (
            "Read, search, or manage two-layer Campaign Memory (server-verified factual chronicle + "
            "bounded LLM tactical notes persisted to campaign_memory.json) at zero action cost."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["read", "add_note", "resolve_note", "search"],
                    "default": "read",
                },
                "text": {"type": "string", "description": "Tactical note text (max 240 chars) for add_note"},
                "category": {
                    "type": "string",
                    "enum": sorted(campaign_memory.VALID_CATEGORIES),
                    "default": "general",
                },
                "target_id": {"type": ["string", "integer", "null"], "description": "Optional target ID/tag/state"},
                "expires_date": {"type": "string", "description": "Optional YYYY-MM-DD expiration date"},
                "note_id": {"type": "string", "description": "Note ID (e.g. N001) for resolve_note"},
                "resolution": {"type": "string", "description": "Optional resolution outcome summary"},
                "query": {"type": "string", "description": "Case-insensitive search query for action='search'"},
                "include_resolved": {"type": "boolean", "default": False},
                "limit": {"type": "integer", "default": 15, "minimum": 1, "maximum": 100},
            },
            "required": ["action"],
        },
    },
    {
        "name": "hoi4_macro",
        "description": (
            "Execute or dry-run a deterministic, non-cheating tactical macro workflow over validated native actions "
            "(organize_command_hierarchy, garrison_unguarded_ports, cover_wartime_frontlines, dismiss_non_decision_popups, "
            "apply_production_plan, prepare_border_frontline, assign_air_theater, tactical_strike_or_exploit, resolve_peace_conference)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "macro": {
                    "type": "string",
                    "enum": list(mcp_macros.VALID_MACROS),
                },
                "params": {
                    "type": "object",
                    "default": {},
                    "description": (
                        "Macro-specific parameters: "
                        "organize_command_hierarchy: auto_split_overcap? (bool, default true: splits >24-div armies before grouping & assigning FM+generals in fast single-capture passes); "
                        "garrison_unguarded_ports: army_index (required non-frontline int; omit to list candidates), max_states? (int, default 4), settings_mask? (int, default 6=VP|PORTS), exclude_frontline_states? (bool, default true: skips coastal states on active land frontlines); "
                        "cover_wartime_frontlines: army_indices (non-empty list of ints); "
                        "dismiss_non_decision_popups: none ({}); "
                        "apply_production_plan: assignments? (dict {line_or_eq: total_factories}) OR use_calculator? (bool), target_days? (int), priority_weights? (dict); "
                        "prepare_border_frontline: target_tag|target_country_id, army_indices (non-empty list of ints; single-capture fast pass); "
                        "assign_air_theater: region_id (int), wing_ids (list[hex_id]|'idle_fighters'|'idle_all'), missions? (list['air_superiority'|'interception'|1|4], default ['air_superiority']); "
                        "tactical_strike_or_exploit: target_province (int) OR multi-target blitz target_provinces (list[int], up to 12) / orders ([{target_province, max_units?, mode?, units?}]), mode? ('auto'|'move'|'attack', default 'auto'), units? (list[hex_id]), army_index? (int), from_provinces? (list[int]), max_units? (1..24), max_units_per_target? (1..6, default 2), min_org_pct? (float, default 30), wait_hours? (optional 1..72: blitz AND advance time in 1 turn returning inline wartime_tactical!); "
                        "resolve_peace_conference: goal? ('balanced'|'annex_all'|'puppet_economy'|'take_navy', default 'balanced'), max_rounds? (1..8, default 6), dismiss_popups? (bool, default true)."
                    ),
                },
                "dry_run": {"type": "boolean", "default": False, "description": "When true, preview planned_steps without mutating game state"},
            },
            "required": ["macro"],
        },
    },
    {
        "name": "hoi4_calculate",
        "description": (
            "Read-only exact pure-runtime mathematical calculators (ZERO action budget cost) using live game state and HOI4 defines. "
            "Use instead of guessing for division templates (`template_optimizer`), frontline/port/supply allocation "
            "(`frontline_allocator`), pre-attack combat odds without fog-of-war peeking (`combat_whatif`), "
            "military factory line assignment (`production_allocator`), civ-to-mil build switch timing "
            "(`industrial_planner`), resource import/refinery/cancel ROI (`trade_roi`), National Focus DAG closure "
            "(`focus_scheduler`), ahead-of-time research timing (`research_scheduler`), PP law/advisor permutation "
            "(`pp_scheduler`), backward war readiness deadlines (`war_countdown_planner`), fastest enemy knockout "
            "routes/surrender limits/special peace paths (`capitulation_planner`), pure live-runtime wartime "
            "pincer encirclement opportunities, cut-off pockets, and own neck risks (`encirclement_planner`), "
            "peacetime expansion target ROI/faction chains/guarantee baits/multi-justify windows (`early_war_roi_planner`), "
            "Army/Navy/Air XP chief/theorist vs zero-attrition/fuel-safe/attaché paths (`xp_optimizer`), "
            "Lend-Lease donor ranking, aid popups, live international market offers, and buy-vs-build ROI (`aid_and_market_optimizer`), "
            "per-state infrastructure ROI, Civ-to-Mil conversion timing & slot priority (`infrastructure_and_conversion_roi`), "
            "trade/conscription/economy law tradeoffs & Total Mob manpower audit (`law_tradeoff_calculator`), "
            "truck/train/convoy budget, hub motorization & low-supply cures (`supply_logistics_planner`), "
            "NSB/BBA/MTG tank/air/navy blueprints & 4:1 fleet screening audit (`equipment_designer_optimizer`), "
            "LaR occupation resistance/compliance laws & optimal garrison template solver (`occupation_garrison_optimizer`), "
            "BBA peace conference warscore & stackable optimizer (`peace_conference_optimizer`), "
            "TfV subject autonomy & convoy-dump annexation ROI (`puppet_and_annex_optimizer`), "
            "LaR agency/collaboration/cryptology timing planner (`intel_and_collab_planner`), "
            "AAT MIO trait tree & GdW Special Project ROI ranker (`mio_and_special_project_planner`), "
            "dual-tier Main Force + industrial-tiered Line-Holder army downsizing & consolidation optimizer (`force_structure_optimizer`), "
            "or `all_summary`. Returned `key_milestones` are automatically tracked in Campaign Memory."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "calculator": {
                    "type": "string",
                    "enum": list(hoi4_calculators.VALID_CALCULATORS),
                },
                "params": {
                    "type": "object",
                    "default": {},
                    "description": (
                        "Optional calculator parameters: template_optimizer (terrain, role, min_width, max_width, min_org, "
                        "max_ic, min_piercing, max_xp, base_template_index), frontline_allocator (sector_weights, "
                        "reserve_fraction, army_cap, include_port_garrison), combat_whatif (template_index|army_index, "
                        "target_province, enemy_profile, attack_directions, attacker_divs, river_crossing, enemy_*), "
                        "production_allocator (target_days, priority_weights), industrial_planner (target_war_date, "
                        "months_until_war, consumer_goods_pct), trade_roi (resources, civ_daily_ic), "
                        "focus_scheduler (target_focuses, target_date, prefer_compounding), "
                        "research_scheduler (target_techs, horizon_days, ahead_reduction_years, banked_days), "
                        "pp_scheduler (target_date, daily_pp_gain, candidates), "
                        "war_countdown_planner (target_war_date, target_new_divisions, justify_days, redeployment_buffer_days), "
                        "capitulation_planner (target_tag, collaboration_pct, assume_naval_capability, include_allies_front), "
                        "encirclement_planner (target_tag, max_cut_size, max_front_depth, include_allies_front, min_pocket_size, max_opportunities), "
                        "early_war_roi_planner (candidate_tags, include_overseas, max_targets, current_world_tension_pct, justify_base_days), "
                        "xp_optimizer (target_domain, target_xp, target_army_xp, target_navy_xp, target_air_xp, prefer_zero_attrition), "
                        "aid_and_market_optimizer (target_equipment, market_civ_cap, market_price_markup, include_training_deficit_signal), "
                        "infrastructure_and_conversion_roi (target_war_date, planned_building_type, resource_weights, max_states, civ_total), "
                        "law_tradeoff_calculator (target_divisions_to_raise, monthly_manpower_burn, foreign_resource_export_civs), "
                        "supply_logistics_planner (truck_reserve_floor, max_recommendations, horizon_days, overseas_divisions), "
                        "equipment_designer_optimizer (domain, tank_role, air_role, target_air_range_km, navy_role, enemy_expected_piercing), "
                        "occupation_garrison_optimizer (goal='auto'|'maximize_compliance'|'minimize_garrison'|'suppress_resistance'), "
                        "peace_conference_optimizer (goal='balanced'|'annex_all'|'puppet_economy'|'take_navy'), "
                        "puppet_and_annex_optimizer (), intel_and_collab_planner (target_tag), mio_and_special_project_planner (), "
                        "force_structure_optimizer (horizon_days, target_strength_pct, divs_per_front_tile, front_tiles, port_garrison_divs)."
                    ),
                },
            },
            "required": ["calculator"],
        },
    },
    {
        "name": "hoi4_finish_session",
        "description": (
            "Pause and finalize the active session report (session.json). Optionally closes "
            "only a private test HOI4 process launched by this MCP server when close_game=true."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "reason": {"type": "string", "default": "MCP_SESSION_FINISHED"},
                "close_game": {"type": "boolean", "default": False},
            },
        },
    },
]

RESOURCE_SPECS = [
    {
        "uri": "hoi4://digest/slim",
        "name": "Slim State Digest",
        "description": "Compact current game state digest with alerts and domains (JSON).",
        "mimeType": "application/json",
    },
    {
        "uri": "hoi4://digest/delta",
        "name": "Delta State Digest",
        "description": "Ultra-minimal incremental digest with alerts and diff only (JSON).",
        "mimeType": "application/json",
    },
    {
        "uri": "hoi4://plan/current",
        "name": "Current Strategic Plan",
        "description": "Active dual-cadence strategic plan and schedule status (JSON).",
        "mimeType": "application/json",
    },
    {
        "uri": "hoi4://briefing/latest",
        "name": "Latest Half-Month Briefing",
        "description": "Latest generated half-month global intelligence briefing (Markdown).",
        "mimeType": "text/markdown",
    },
    {
        "uri": "hoi4://memory/chronicle",
        "name": "Campaign Memory Chronicle & Notes",
        "description": "Server-verified campaign chronicle and active tactical notes (Markdown).",
        "mimeType": "text/markdown",
    },
    {
        "uri": "hoi4://map/theater",
        "name": "ASCII Theater Map",
        "description": "Pure-text 2D theater map, quadrant balance, and defensive warnings (Markdown).",
        "mimeType": "text/markdown",
    },
    {
        "uri": "hoi4://world/opening",
        "name": "Opening & Runtime World Intel",
        "description": "Baseline and live world comparison across majors and neighbors (Markdown).",
        "mimeType": "text/markdown",
    },
    {
        "uri": "hoi4://calc/overview",
        "name": "Mathematical Calculator Overview",
        "description": "Quantitative baselines across all 25 pure-runtime calculators (production, industrial switch, trade ROI, frontlines, templates, combat, focus, research, PP, war countdown, capitulation, encirclement, early war ROI, XP, aid & market, infra/conversion ROI, law tradeoffs, supply logistics, equipment designer) (Markdown).",
        "mimeType": "text/markdown",
    },
]
_RESOURCE_BY_URI = {r["uri"]: r for r in RESOURCE_SPECS}

PROMPT_SPECS = [
    {
        "name": "opening_grand_strategy",
        "description": "Structured opening grand-strategy audit before unpausing day 1 (focus tree, world intel, economy, command hierarchy, and initial plan).",
        "arguments": [
            {"name": "country_tag", "description": "Optional player country tag (e.g. GER, SOV, CHI)", "required": False},
            {"name": "goal", "description": "Optional campaign objective or war timeline", "required": False},
        ],
    },
    {
        "name": "wartime_frontline_audit",
        "description": "Structured wartime frontline, theater map, unguarded port, and ally-call audit before advancing time.",
        "arguments": [
            {"name": "enemy_tag", "description": "Optional primary war opponent tag", "required": False},
            {"name": "theater", "description": "Optional theater scope (auto|war|homeland|all)", "required": False},
        ],
    },
    {
        "name": "logistics_and_deficit_triage",
        "description": "Triage equipment deficits, production lines, resource imports, supply nodes, and division template efficiency.",
        "arguments": [
            {"name": "focus_equipment", "description": "Optional equipment archetype to prioritize", "required": False},
        ],
    },
    {
        "name": "loop_recovery_critique",
        "description": "Diagnose and recover from repeated rejections, 0h time.wait spins, commander/factory thrashing, or same-date stagnation.",
        "arguments": [
            {"name": "error_code", "description": "Optional error or loop_warning code", "required": False},
            {"name": "operation", "description": "Optional failing operation name", "required": False},
        ],
    },
]
_PROMPT_BY_NAME = {p["name"]: p for p in PROMPT_SPECS}


def _render_prompt(name, arguments=None):
    """Render structured workflow prompt messages for `prompts/get`."""
    spec = _PROMPT_BY_NAME.get(name) if isinstance(name, str) else None
    if spec is None:
        raise ValueError(f"UNKNOWN_PROMPT:{name}")
    args = arguments if isinstance(arguments, dict) else {}

    def _clean_arg(key, default):
        val = args.get(key)
        if val is None or isinstance(val, (bool, list, dict)):
            return default
        s = str(val).strip()
        return s if s else default

    if name == "opening_grand_strategy":
        tag = _clean_arg("country_tag", "your country")
        goal = _clean_arg("goal", "early core/claim expansion and favorable war snowballing")
        text = (
            f"Run the Opening Grand Strategy Audit for {tag} (goal: {goal}):\n"
            "0a. Pre-Play User Objective & Deadline Confirmation (MANDATORY BEFORE UNPAUSING):\n"
            "   - Ask the user in plain language which play mode they want: (A) `competitive_master` (default: play like a top HOI4 grandmaster to expand/win/speedrun) or (B) `feature_test` (systematic feature-coverage test; TODO: future large-mod testing).\n"
            "   - If the user sets a target date (e.g. mid-1938), explicitly ask what minimum concrete milestones MUST be finished BEFORE that date, and save `play_mode`, `deadline_date`, and `deadline_milestones` in `hoi4_plan`.\n"
            "   - ANTI-CLOCK-RUNNING IRON RULE: NEVER treat 'reaching the target date' as the task itself! A target date is a deadline to maximize results BEFORE. NEVER stuff 500-1100d ahead-of-time techs (e.g. atomic_research) to dodge `time.wait` interruptions, NEVER hoard 250+ PP unspent, NEVER ignore severe resource deficits, and NEVER skip `semi_annual_global_plan` reviews.\n"
            "0. HOI4 1.20.1.0 Core Win-Condition Rules (read `docs/hoi4-gameplay-primer.md` if unfamiliar):\n"
            "   - Maximum ROI in HOI4 is ALWAYS fast core/claim annexation via focus + early-war factory snowballing, NEVER passive peaceful sim-city.\n"
            "   - Meet key expansion focus prerequisites on time (e.g., fielded manpower for Anschluss/Sudetenland; unifying core warlords).\n"
            "   - NEVER research >1 year ahead-of-time without strong reduction bonuses; land majors do NOT burn 1936-1938 slots on naval ships; in HOI4 1.20 `atomic_research` alone unlocks NEITHER reactors nor nukes (requires nuclear_facility + scientist breakthroughs + Special Projects).\n"
            "   - Unlock Grand/Sub-Doctrines via XP (does not use research slots), assign MIOs to active military lines & spend trait points, staff idle Special Project facilities with scientists, and trim surplus or exporter-shrunk trade contracts immediately.\n"
            "1. Read `hoi4://briefing/latest` (or `hoi4_briefing(section='all')`) and `hoi4://world/opening` to benchmark stronger neighbors and spirits.\n"
            "2. Inspect the full National Focus Tree via `hoi4_inspect_domain(domain='focus', filter_id='all')`, `hoi4_calculate('focus_scheduler')`, and `hoi4_calculate('research_scheduler')`.\n"
            "3. Inspect military theater layout via `hoi4_inspect_domain(domain='military', filter_id='theater_map')` (or read `hoi4://map/theater`) and template/force structure via `hoi4_calculate('force_structure_optimizer')`.\n"
            "4. Commit your full dual-cadence plan via `hoi4_plan` (`overall_strategy`, `focus_roadmap`, `focus_queue`, `research_priorities`, `pp_spending_plan`, `doctrine_and_template_plan`, `industrial_plan`, `military_and_frontline_plan`, `diplomacy_and_war_plan`, `war_plan`, `guarded_states`).\n"
            "5. Resolve all setup gates (research slots, focus, civs, mils, MIOs, scientists, `hoi4_macro(macro='organize_command_hierarchy')`, and `hoi4_memory(action='add_note')`) before advancing time."
        )
    elif name == "wartime_frontline_audit":
        enemy = _clean_arg("enemy_tag", "active war opponents")
        scope = _clean_arg("theater", "war").lower()
        if scope not in theater_map.VALID_SCOPES:
            scope = "war"
        text = (
            f"Run a Wartime Frontline & Theater Audit against {enemy}:\n"
            f"1. Inspect the 2D theater map via `hoi4_inspect_domain(domain='military', filter_id='theater_map:{scope}')` (and `hoi4://map/theater`) for North/South/East/West force balance and `!` gaps / `P` unguarded ports.\n"
            "2. Inspect `hoi4_inspect_domain(domain='military', filter_id='frontlines')` and `filter_id='defense'` for ordered frontline chains and contiguous `guarded_states`.\n"
            "3. Verify `alerts.callable_allies_not_called` (`diplomacy.call_ally`), `alerts.armies_missing_frontline` (`hoi4_macro(macro='cover_wartime_frontlines')` with explicit `army_indices`), and `alerts.unguarded_coastal_ports` (`hoi4_macro(macro='garrison_unguarded_ports')` with a dedicated reserve army).\n"
            "4. Keep reserve/training armies separate from real-enemy frontlines, verify `divisions_without_orders` is empty, and record tactical theater notes in `hoi4_memory`."
        )
    elif name == "logistics_and_deficit_triage":
        eq = _clean_arg("focus_equipment", "highest-deficit equipment")
        text = (
            f"Run Logistics & Equipment Deficit Triage (focus: {eq}):\n"
            "1. Read `hoi4_observe_digest(detail='delta')` (or `hoi4://digest/delta`) for `equipment_deficits`, `resource_deficits`, `frontline_supply_overload`, and `idle_mil_factories`.\n"
            "2. Inspect `hoi4_inspect_domain(domain='production', filter_id='choices')`, `filter_id='trade'`, and `hoi4_inspect_domain(domain='inventory')`.\n"
            "3. Inspect `hoi4_inspect_domain(domain='military', filter_id='supply_nodes')` and `filter_id='template_calc'` to identify overloaded supply hubs (upgrade `supply.set_motorization` where needed) and training/template bottlenecks.\n"
            "4. Reallocate military factories with `production.assign(parameter=line, secondary=NEW_TOTAL)` in one clean pass per line (never thrash repeatedly), import missing resources via `trade.import`, and save supply priorities via `hoi4_memory`."
        )
    else:
        err = _clean_arg("error_code", "active loop_warning")
        op = _clean_arg("operation", "failing action")
        text = (
            f"Execute Loop Recovery Critique for `{err}` on `{op}`:\n"
            "1. STOP repeating the identical operation/parameters immediately.\n"
            "2. Read `hoi4_observe_digest(full_refresh=True, detail='slim')` and `hoi4://memory/chronicle` to resynchronize `action_revision`, review `alerts.all_blocking_gates`, and recall prior decisions.\n"
            "3. For `STALE`/`REVISION` errors: use the refreshed `action_revision`. For `NOOP_TIME_WAIT_SPIN`: clear `pending_events`, `pending_popups` (`hoi4_macro(macro='dismiss_non_decision_popups')`), `briefing_unread`, and all blocking setup/frontline gates first.\n"
            "4. For `REPEAT_REJECTION_LOOP` or `COMMANDER_OR_FACTORY_THRASHING`: inspect the target domain (`hoi4_inspect_domain`) or query fresh `*_options` once, verify valid IDs/preconditions, and record the lesson via `hoi4_memory(action='add_note', category='hypothesis')`."
        )
    return spec["description"], [{"role": "user", "content": {"type": "text", "text": text}}]

render_prompt = _render_prompt

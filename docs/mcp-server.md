# Agent Tool Integration & Stdio MCP Server

## Architecture: External API Runner vs. Native Agent Tool Control

This repository supports two ways to drive Hearts of Iron IV exclusively through structured game state observations and validated semantic actions:

1. **Standalone External HTTP LLM Runner** (`tools/watch_llm_play.py` -> `tools/llm_player.py`):
   - Stages an isolated singleplayer host (`prepare_test_host.py`), launches windowed `hoi4.exe`, waits for `capabilities.actions.available`, and runs `llm_player.run_llm_session(...)`.
   - On every paused turn, `OpenAICompatibleClient` sends the compressed digest (`digest_version: "1.2"`), dual-cadence strategic plan metadata, and `bot_strategy` hints over HTTP `/chat/completions`, supporting single actions, batches, read-only `inspect` queries, and non-action `plan` updates.

2. **Direct Stdio MCP Server for External Agent Tools** (`tools/mcp_server.py`):
   - Runs as a stdlib-only JSON-RPC 2.0 stdio **Model Context Protocol (MCP)** server (supporting both newline-delimited JSON-RPC and `Content-Length:` framing).
   - No external HTTP API key is needed: coding/desktop Agents (Antigravity, Claude Code, Codex, DeepSeek harnesses, OpenCode) inspect game state, maintain long-horizon plans, and submit validated semantic actions directly via MCP tool calls.
   - Zero stdout pollution: subprocess and session logs are routed away from stdout so the JSON-RPC stream stays clean.

## Exposed MCP Tools & Context-Budget Design

To sustain multi-year campaigns (unbounded by default: `max_actions=None`, `max_hours=None`, `max_seconds=None`; optionally configurable up to `10,000,000` hours, `1,000,000` actions, and `8,640,000` seconds) without blowing up context windows:

1. **Direct Agent Onboarding Guide**: See [agent-play-guide.md](agent-play-guide.md) for `hoi4_attach_session` (`bridge.cfg` / `test/reports/real_host` / `host='auto'`), `guard_mode` (`"advisory"` default vs `"guided"` opt-in), parameter semantics, runtime localization (`localization.resolve`), `focus.describe`, and `world.observe`.
2. **Compact Action Receipts (`< 1.5 KB` default) & Guard Modes (`advisory` default | `guided` opt-in)**:
   - `hoi4_act` and `hoi4_act_batch` default to `return_mode="compact"` (`status`, `world`, `action_revision`, `date`, `remaining`, `dispatched` with `advanced_hours`, `alerts`, `diff`, `cached_options`, inline `pending_events`, optional non-blocking `staff_notes`, optional `resolved_aliases` / `auto_prefetched_quote`, and `touched` domain summaries including `military.training`, `military.war`, and `frontline_status`).
   - **Semantic Aliases, `dry_run=true`, & `auto_quote=true`**:
     - Both `hoi4_act` and `hoi4_act_batch` resolve human-readable aliases strictly against live state catalogs via `semantic_resolver` (`focus_key`/titles, research tech names, construction state & building names like `"civ"`/`"mil"`, production equipment/lines, laws/advisors/ideas, decision keys, country tags like `"POL"`, training template names, `time.wait` `days`/`"14d"`/`"24h"`, and `military.area_defense_create` presets like `"ports_vp"`/`"ports_coast_vp"`), recording `resolved_aliases` in receipts.
     - Both `hoi4_act` and `hoi4_act_batch` support `dry_run=true` for zero-cost pre-flight normalization, `episode.validate_decision` checks (marking quote-dependent batch follow-ups as `depends_on_prior_step`), rejection feedback, and `staff_notes` preview without mutating state or spending action budget.
     - `hoi4_act` defaults to `auto_quote=true`, safely prefetching missing/stale read-only quotes (`decisions.describe`, `air.region_options`, `navy.fleet_region_options`, `diplomacy.justification_options`, `diplomacy.declaration_options`, `military.army_leader_options`, `military.frontline_options`, `military.offensive_options`, `military.order_options`, `market.observe`, `equipment.designer_observe`) when valid on `(world, action_revision)` and recording `auto_prefetched_quote`.
   - **Guard Modes (`guard_mode` on `hoi4_launch_test_game` / `hoi4_attach_session`)**:
     - `"advisory"` (default): ONLY `COUNTRY_CAPITULATED` and `EVENT_CHOICE_REQUIRED_BEFORE_WAIT` hard-block `time.wait`; strategic/housekeeping alerts mark `"blocking": false`, and calculator/plan/war-readiness/offensive guidance surfaces in non-blocking `staff_notes` (`research.start`/`replace` >365d ahead, `construction.queue` civ past optimal switch date, `production.assign` >=50% cut at >=50% efficiency, `military.template_update` width packing, `evaluate_plan_deviation`, `PREWAR_OFFENSIVE_PLANNING_ARROW`, and `WAR_DECLARATION_WITHOUT_FRONTLINE`).
     - `"guided"` (opt-in): enforces `UNRESOLVED_SETUP_ALERTS_BLOCK_TIME_WAIT`, `BRIEFING_UNREAD_BLOCKS_TIME_WAIT`, `FULL_BRIEFING_REQUIRED_BEFORE_PLAN_REVIEW`, `PLAN_DEVIATION_*`, `WAR_DECLARATION_WITHOUT_FRONTLINE`, and neutral `military.plan_enable` (`OFFENSIVE_TARGET_NOT_AT_WAR`) gates. `CALLABLE_ALLIES_NOT_CALLED` and `NEUTRAL_FRONTLINE` remain non-blocking in BOTH modes.
   - **Zero-Hour Spin Protection (`noop_blocked`) & Capitulation Detection**:
     - If `time.wait` advances `0` hours due to an interruption, the receipt returns `status: "noop_blocked"` with decoded `blocked_by` reasons and `unblock_hints`.
     - `diplomacy.justify_state` receipts immediately attach `target_tag`, `estimated_days`, and `estimated_completion_date` (plus `diff.justifications_started`).
     - Player capitulation / war-loss puppet transitions surface `alerts.country_capitulated`, set `stop_code: "CAPITULATED"` (`status: "stopped"`), and block further `time.wait` (`COUNTRY_CAPITULATED`).
   - **Wartime & Pre-War Frontline Safeguards (`战线`)**:
     - `frontline_options` and `offensive_options` enrich every option with `controller_tag`, `relation` (`at_war` / `justifying_war` / `neutral`), `already_assigned_armies`, and `valid_wartime_targets` (plus `NO_TARGET_ON_CONTROLLER_AT_WAR` warning when `0`).
     - `military.offensive_create` is never blocked for pre-war Planning Bonus preparation (`PREWAR_OFFENSIVE_PLANNING_ARROW` note); in `guided` mode only, `diplomacy.declare_war` requires a border frontline, fallback line, or area-defense order (`WAR_DECLARATION_WITHOUT_FRONTLINE`) and `military.plan_enable` rejects neutral targets while at war (`OFFENSIVE_TARGET_NOT_AT_WAR`).
   - **Safe Stale Snapshot Auto-Resync (`OBSERVATION_STALE_NO_RESEND`)**:
     - If a live `hoi4_act` / `hoi4_act_batch` fails with `OBSERVATION_STALE_NO_RESEND`, the server automatically runs `session.refresh_full()` in-place WITHOUT resending the action, returning `auto_resynced: true` with refreshed `world` and `action_revision` so the LLM can re-issue directly.
   - `world` and `action_revision` are optional on `hoi4_act` / `hoi4_act_batch` (auto-filled from the live session snapshot).
2. **Slim & Delta Digests (`digest_version: "1.2"`) & Full-Tree / Spatial Drill-Down (`~0.5–8 KB`)**:
   - `hoi4_observe_digest` defaults to `detail="slim"` (`~3–5.5 KB`; omits unchanged static `allowed_operations` after the first turn via `allowed_operations_unchanged: true`, while `detail="full"` returns all static tables).
   - `hoi4_observe_digest(detail="delta")` returns an ultra-compact `~0.5–1 KB` incremental digest (`schema`, `digest_version`, `detail: "delta"`, `meta` without `allowed_operations` unless changed via `allowed_operations_changed`, `alerts`, `diff`, plus `loop_warning` / `memory_summary`).
   - All `hoi4_observe_digest` modes inject `meta.memory_summary` and (when active) `alerts.loop_intervention`.
   - `hoi4_observe_digest(full_refresh=true)` captures live HOI4 state via `refresh_full()` while preserving valid `cached_options` (`frontline_options`, etc.) when `(session, world, action_revision)` still match.
   - `hoi4_inspect_domain` provides zero-cost drill-downs, including:
     - **Full National Focus Tree** (`domain="focus"`): `filter_id="tree"` (overview + paged nodes), `"tree:<page>"`, `"all"` (entire country focus tree with coordinates, days, AND/OR prerequisites, mutual exclusions, available/bypass summaries, rewards, and live status), `"branch:<root_or_shortcut>"`, or `"<focus_key_or_keyword>"` (with `ancestor_path`).
     - **Live International Market & Aid** (`domain="politics"`, `filter_id="market"`): auto-refreshes read-only `market.observe` when supported (`1.20.1.0`), returning live `offers`, `market_access_targets`, `lend_lease_targets`, `lend_lease_archetypes`, and `attache_targets`.
     - **ASCII Theater Map & Spatial Frontlines (`战线` / `漏防`)** (`domain="military"`): `filter_id="theater_map"` or `"theater_map:<auto|war|homeland|all>"` (pure-text 2D ASCII theater grid, North/South/East/West/Overseas force balance, defensive warnings, and rendered `markdown`), `"frontlines"` / `"gaps"`, `"province:<id>"`, or `"state:<id_or_name>"`.
3. **Runtime Localization, World Telemetry, & Half-Month Briefings**:
   - At attach and state refreshes, the server resolves runtime localized names via native `localization.resolve`, captures public world politics/factions/national spirits/static modifiers/researched techs via `world.observe` (`world_opening.md/.json`, `hoi4_inspect_domain(domain="world")`), and calls allies during wartime via `diplomacy.call_ally`.
   - Half-month briefings (`hoi4_briefing`) regenerate both on 1st/15th boundaries and immediately on war status transitions, reporting territory changes and low-supply alerts.
4. **Dual-Cadence Global Strategic Planning (`hoi4_plan`)**:
   - Coexists two independent, non-conflicting schedules at zero action cost across all pillars (`focus_roadmap`, `research_priorities`, `pp_spending_plan`, `doctrine_and_template_plan`, `industrial_plan`, `military_and_frontline_plan`, `diplomacy_and_war_plan`):
     1. Mandatory **Campaign Opening Global Audit** (`opening_global_plan`) + default **6-Month (`180`-day) Global Review** (`semi_annual_global_plan`).
     2. Optional LLM-defined **Custom Review Cadence** (`custom_interval_days` `7..720` and/or `custom_next_review_date` `"YYYY-MM-DD"`), where `review_scope="custom"` updates interim checkpoints without delaying or resetting the 6-month global schedule.
   - **Plan Feasibility Audit & Guided Gates**: `hoi4_plan(action="update")` always attaches a non-blocking `plan_feasibility_check` combining `focus_scheduler`, `industrial_planner`, and `war_countdown_planner`. In `guard_mode="guided"`, `diplomacy.justify_state` / `declare_war` require matching `war_plan` entries and XOR focus pivots require updating `focus_roadmap` (`PLAN_DEVIATION_*`); in default `guard_mode="advisory"`, those surface in `staff_notes`.
   - Receipts carry a tiny `plan` line (`age_days`, `next_focus`, `focus_on_plan`, `war_targets`). `bot_strategy` lists `planned_wars` and ranks `focus_priority` by the roadmap first.
4. **Half-Month Global Briefing (`hoi4_briefing`)**:
   - Generated on attach and whenever the game date crosses the 1st/15th of a month, as `<run_dir>/briefings/<YYYY-MM-DD>.md` (human readable) + `.json` (agent). Embeds `optimal_dashboard` (across all 25 pure-runtime calculators: core economy/time/military keys + `xp`, `aid_market`, `infra_conversion`, `laws`, `logistics`, `force_structure`, `fleet_audit`, `occupation_garrison_optimizer`, `peace_conference_optimizer`, `puppet_and_annex_optimizer`, `intel_and_collab_planner`, `mio_and_special_project_planner`, peacetime `early_war`, and wartime `capitulation` & `encirclement`) in both Markdown and `hoi4_briefing(section="summary")`.
   - In `guard_mode="guided"`, `section="summary"` clears `BRIEFING_UNREAD_BLOCKS_TIME_WAIT` and `section="all"` is required before scheduled `hoi4_plan` reviews (`FULL_BRIEFING_REQUIRED_BEFORE_PLAN_REVIEW`); in `"advisory"` mode, unread briefings emit non-blocking reminders.
   - Army command caps: army groups over the Field Marshal's `max_armies` are allowed but flagged (`alerts.army_groups_over_cap`, receipt warning `FIELD_MARSHAL_OVER_CAP_NOT_RECOMMENDED`); uneven armies raise `alerts.army_imbalance`.
5. **Auto-Sequenced Multi-Chunk Batches, Loop Detection, Two-Layer Memory & Macros**:
   - `hoi4_act_batch` coalesces duplicate `events.dismiss_popup` IDs, auto-partitions SOLO-ONLY / INDEX-0-ONLY / TERMINAL-ONLY / `military.army_training` / consecutive context-shifting ops (`military.deploy`, `events.accept_popup`, `military.redeploy`, `military.cancel`) / `*_options -> create/assign` chains, supports `auto_quote=true` (including `military.move`/`attack`, `military.frontline_create`, `military.offensive_create`, `military.army_leader_assign`, `market.purchase`), accepts `op`/`ops` aliases, chunks `time.wait > 720h` (`days`), and surfaces exact `failed_decision`/`failed_index`/`completed_in_batch` diagnostics on native rejections.
   - **Loop & Stagnation Intervention (`loop_warning`)**: Every `hoi4_act` / `hoi4_act_batch` attempt (including `noop_blocked` and rejections/errors) feeds `LoopDetector`. Repeated rejections, 0h `time.wait` spins, commander/factory thrashing, or same-date stagnation attach `loop_warning` (with `critique_hint`) to receipts/errors and `alerts.loop_intervention` in `hoi4_observe_digest`.
   - **Two-Layer Campaign Memory (`hoi4_memory`)**: Persisted to `<output_dir>/campaign_memory.json` (auto-reloaded on re-attach). Separates immutable server-verified `chronicle` milestones from bounded LLM tactical `notes` and bounded `active_schedules` (max 32 calculator milestones auto-recorded by `hoi4_calculate`, auto-pruned via `reconcile_schedules` on completed focuses/installed laws/wartime switch, surfacing due/overdue items in `alerts.schedule_milestones_due`).
   - **Deterministic Macros (`hoi4_macro`)**: Non-cheating workflows over validated actions (`organize_command_hierarchy` with `auto_split_overcap` + single-capture leader assignment, `garrison_unguarded_ports`, `cover_wartime_frontlines`, `dismiss_non_decision_popups`, `apply_production_plan`, `prepare_border_frontline` single-capture pass, `assign_air_theater`, `tactical_strike_or_exploit` up to 24 units / 12 targets + optional `wait_hours` 1-turn blitz-and-wait, `resolve_peace_conference` one-shot treaty solver) supporting `dry_run=true` previews. Wartime `time.wait` receipts also inline compact `wartime_tactical` (`empty_walkins`, `front_openings`, `top_knockout_vp`), and `military.unit_disband` / `unit_change_template` batch in a single capture.
    - **Flavor News Auto-Resume, `focus_queue`, Auto Frontline Guard & Elastic Lure**: `time.wait` defaults to `auto_resolve_flavor_events=true` (auto-acknowledging single-selectable-option zero-effect flavor news and non-interactive `can_accept!=true` popups, plus auto-starting `hoi4_plan(focus_queue=[...])`). In wartime, all active enemy-bordering frontline states are auto-watched for `territory_lost` UNLESS listed in `hoi4_plan(lure_states=[...])` for elastic defense (`encirclement_planner.elastic_lure_opportunity`); `alerts.commander_trait_available` and `alerts.empty_enemy_walkins` surface assignable general traits and confirmed-empty adjacent enemy tiles even in `delta` digests.
6. **Zero-Cost Mathematical Calculators (`hoi4_calculate` & `hoi4://calc/overview`)**:
   - Pure-stdlib exact live-runtime calculators (`tools/hoi4_calculators.py`) driven exclusively by live state and `hoi4_defines` (zero disk scanning, zero cheats, zero fog-of-war peeking, zero action budget cost): `template_optimizer`, `frontline_allocator`, `combat_whatif`, `production_allocator`, `industrial_planner` (quadratic efficiency ramp + `line_swap_analysis`), `trade_roi`, `focus_scheduler`, `research_scheduler`, `pp_scheduler`, `war_countdown_planner`, `capitulation_planner` (surrender limits linked to live LaR `intelligence.collaborations`, core VP worth, terrain-weighted frontline routes, faction-major checks, special white-peace/collapse events), `encirclement_planner` (pure live-runtime cut-off enemy pockets, 1–3 tile pincer encirclement opportunities, `elastic_lure_opportunity` concave lure-and-snipe plans, and own frontline neck-risk warnings; params `target_tag`, `max_cut_size`, `max_front_depth`, `include_allies_front`, `min_pocket_size`, `max_opportunities`), `early_war_roi_planner` (peacetime target ROI ranking, faction-major snipes, guarantee baits, staggered multi-justify <25% WT windows; params `candidate_tags`, `include_overseas`, `max_targets`, `current_world_tension_pct`, `justify_base_days`), `xp_optimizer` (Army/Navy/Air XP chief/theorist PP timing vs zero-attrition/fuel-safe exercising; params `target_domain`, `target_xp`, `target_army_xp`, `target_navy_xp`, `target_air_xp`, `prefer_zero_attrition`), `aid_and_market_optimizer` (inbound Lend-Lease popups, donor route scoring, AAT market buy-vs-build ROI, legal `military.train` deficit signaling; params `target_equipment`, `market_civ_cap`, `market_price_markup`, `include_training_deficit_signal`), `infrastructure_and_conversion_roi` (per-state infra ROI, Civ->Mil conversion vs new MILs, multi-building slot priority; params `target_war_date`, `planned_building_type`, `resource_weights`, `max_states`, `civ_total`), `law_tradeoff_calculator` (trade/conscription/economy law tradeoffs, premature `service_by_requirement` & Total Mob `-3%` manpower wipeout audit; params `target_divisions_to_raise`, `monthly_manpower_burn`, `foreign_resource_export_civs`), `supply_logistics_planner` (truck/train/convoy budget, prioritized hub motorization, low-supply cures; params `truck_reserve_floor`, `max_recommendations`, `horizon_days`, `overseas_divisions`), `equipment_designer_optimizer` (NSB/BBA/MTG tank/air/navy blueprints & 4:1 fleet screening audit; params `domain`, `tank_role`, `air_role`, `target_air_range_km`, `navy_role`, `enemy_expected_piercing`), `occupation_garrison_optimizer` (LaR resistance/compliance law optimization & garrison template MP/IC-per-suppression ranking; params `goal`), `peace_conference_optimizer` (BBA warscore knapsack & stackables), `puppet_and_annex_optimizer` (TfV subject autonomy & convoy-dump annexation ROI), `intel_and_collab_planner` (LaR agency/collab/cryptology schedule), `mio_and_special_project_planner` (AAT MIO trait tree & GdW Special Project ROI), `force_structure_optimizer` (dual-tier Main Force + industrial-tiered Line-Holder downsizing & equipment-conservation consolidation; params `horizon_days`, `target_strength_pct`, `divs_per_front_tile`, `front_tiles`, `port_garrison_divs`), and `all_summary`.
   - Diplomatic & market operations (`1.20.1.0`): `diplomacy.improve_relations`, `diplomacy.stop_improving`, `diplomacy.request_military_access`, `diplomacy.send_attache(target, 0|1|'send'|'recall')`, `diplomacy.request_market_access(target, 0|1|'request'|'revoke')`, `diplomacy.request_lend_lease(donor, 0|'fuel'|<archetype>)`, `market.observe` (read-only), and `market.purchase(offer_index, civs=1..15, amount=...)` (with `auto_quote=true` prefetching `market.observe`).
   - Native Full-DLC operations (`1.20.1.0`, strictly fail-closed on unknown builds):
     - **NSB/BBA/MTG Equipment Designer**: `equipment.designer_observe` (106, `hoi4_inspect_domain('designer')`) & `equipment.create_variant(parameter=0|1, designer_spec={...})` (107).
     - **LaR Occupation Governance**: `occupation.observe` (108, `hoi4_inspect_domain('occupation')`), `occupation.set_law(0|tag, law_key)` (109), `occupation.set_garrison_template(0|tag, template_name)` (110).
     - **AAT MIO Traits**: `mio.observe` (111, `hoi4_inspect_domain('mio_traits')`) & `mio.unlock_trait(mio_key, trait_key)` (112).
     - **GdW Special Projects**: `research.observe` emits `breakthroughs` & project pool (`start_project_supported`); `research.start_special_project(facility_id, project_key)` (113).
     - **BBA Balance of Power & Full Peace Demands**: `politics.observe` emits active `balance_of_power` (`hoi4_inspect_domain('bop')`); `peace.select_puppet` (114) & `peace.select_action` (123: `take_state`, `puppet`, `liberate`, `force_government`, `take_navy` + stackables `demilitarized_zone`, `war_reparation`, `resource_rights`, `dismantle_military_industry`).
     - **LaR Intelligence Agency, Operations & Cryptology**: `intelligence.observe` (115, `hoi4_inspect_domain('intelligence')`, incl. `cryptology` targets/progress), `create_agency` (116), `upgrade_agency` (117), `recruit_operative` (118), `assign_operative_mission` (119), `start_operation` (120), `set_decryption` (125), `activate_decryption` (126).
     - **TfV Subject Autonomy & Annexation**: `politics.observe` emits `subjects_autonomy` (`hoi4_inspect_domain('autonomy')`); `politics.change_subject_autonomy(subject_tag, 'lower'|'annex'|'raise'|'free')` (124).
     - **Naval Invasion, Paradrop & Full 18-Bit Air Missions**: `military.naval_invasion_create` (121) & `military.paradrop_create` (122) with `military.plan_enable`/`frontline_delete` support and `invasion_capacities`; `air.mission_enable`/`disable` unlocked across all 17 non-training missions (`air_superiority`, `cas`, `interception`, `strategic_bomber`, `naval_bomber`, `paradrop`, `port_strike`, `attack_logistics`, `air_supply`, `recon`, `naval_patrol`, etc.).
      - **Plan-1 Competitive Combat, Industry, Air/Navy & Diplomacy Ops (127–151)**: `military.activate_ability` (127: `force_attack`/`last_stand`/`staff_office_plan`), `military.cancel_training` (128), `military.template_duplicate` (129, 0-XP clone), `military.leader_learn_trait` (130), `production.swap_variant` (131, in-place efficiency retention), `production.set_conversion` (132), `mio.set_policy` (133), full 10-mission `navy.set_mission (0..9)` + `navy.set_engagement` (134) + `navy.set_repair_mode` (135) + `production.create_naval` (136) + `production.assign_dockyards` (137) + `navy.refit_ship` (138), `air.deploy_wing` (139) + `air.rebase_wing` (140) + `air.disband_wing` (141) + `airbases[]` overcrowding readout, `construction.queue_province` (142: `naval_base`/`bunker`/`coastal_bunker`/`supply_node`) + `construction.build_railway` (143), `diplomacy.faction_action` (144: 15 faction/guarantee/NAP/docking actions), `diplomacy.send_volunteers`/`recall_volunteers` (145–146), `diplomacy.send_lend_lease` (147), `market.sell` (148), `politics.release_nation` (149), `intelligence.become_spymaster` (150), and `peace.pass` (151).
   - Military order semantics: `military.frontline_delete(army_index, order_id)` deletes frontlines, area-defense orders (`native_type=5`), and fallback lines (`fallback=true`); `military.army_fill(army_index_or_0, max_divisions_to_add_or_0)` fills up to `secondary` divisions (`0` = all free slots up to commander cap) on unassigned, frontline, fallback, or area-defense armies (attaching `military.plan_assign` only when a standard frontline root order exists).
   - High-SNR routing: proactive calculator nudges converge into `alerts.recommended_calculators` (at most Top-3 per turn with live numeric hooks and `suggested_params`, quiet when no threshold fires; severe wartime supply crises escalate to priority 96, and `encirclement_planner` emits `launch_readiness` + `actionable` pocket flags) alongside context-aware peacetime/wartime `optimal_dashboard` and non-blocking `staff_notes` on action receipts.
   - Semantic aliases & error recovery: `peace.select_take_state` resolves country tags/state names and auto-repairs unique omitted/swapped `(state_id, target_country)` pairs; `military.army_leader_assign`/`army_group_leader_assign` accept leader names; `hoi4_inspect_domain` aliases `units`/`armies`/`frontlines`/`map`/`diplomacy`/`market`; unknown MCP tools and operations return `did_you_mean` suggestions; `military.redeploy` pre-checks active unit/target combat before native dispatch.

| Tool | Purpose | Typical Size | Consumes Action Budget? |
| :--- | :--- | :--- | :--- |
| `hoi4_launch_test_game` | Stage fresh `test/reports/<name>` host, launch isolated singleplayer `hoi4.exe`, open session (`guard_mode`: `advisory` default \| `guided`) | `~5.5 KB` | No |
| `hoi4_attach_session` | Attach to a running singleplayer host (`host='auto'` auto-detects `real_host` / `bridge.cfg` or explicit private host; all args optional; `guard_mode`: `advisory` default \| `guided`) | `~5.5 KB` | No |
| `hoi4_observe_digest` | Read `delta` (`~0.5–1 KB`), `slim` (`~3–5.5 KB`, deduplicated `allowed_operations`), or `full` digest (`v1.2`); `full_refresh=true` resyncs | `~0.5–5.5 KB` | No |
| `hoi4_inspect_domain` | Read-only drill-down: `focus` (`tree`, `all`, `branch:...`), `military` (`theater_map[:scope]`, `frontlines`, `province:...`, `commanders`, `templates`), `politics` (`market`, `diplomacy`, `laws`, `advisors`, `ideas`, `decisions`), `research`, `production` | `~1–8 KB` | No |
| `hoi4_plan` | Get/update dual-cadence Global Strategic Plan, structured `war_plan`, and non-blocking `plan_feasibility_check` | `~0.8–2 KB` | No |
| `hoi4_briefing` | Read the half-month global briefing (`summary` with `optimal_dashboard` / `all` / one section) | `~1.6–11 KB` | No |
| `hoi4_memory` | Read, search, add, or resolve bounded Campaign Memory chronicle, tactical notes, & calculator `active_schedules` | `~0.5–3 KB` | No |
| `hoi4_macro` | Dry-run or execute 9 deterministic tactical macros (`organize_command_hierarchy`, `garrison_unguarded_ports`, `cover_wartime_frontlines`, `dismiss_non_decision_popups`, `apply_production_plan`, `prepare_border_frontline`, `assign_air_theater`, `tactical_strike_or_exploit`, `resolve_peace_conference`) | `~0.5–2 KB` | Only when mutating |
| `hoi4_calculate` | Read-only mathematical calculators (all 25 pure-runtime calculators + `all_summary`; auto-records `key_milestones`) | `~1–4 KB` | No |
| `hoi4_act` | Validate & execute 1 semantic action (semantic aliases, `days`, `dry_run`, `auto_quote`, `compact` receipt, `staff_notes`) | `< 1.5 KB` | No if `dry_run` else 1 op |
| `hoi4_act_batch` | Validate & execute 1..16 semantic actions (aliases, `dry_run`, popup deduping & auto-sequenced chunking) | `< 1.5 KB` | No if `dry_run` else 1..16 ops |
| `hoi4_finish_session` | Pause, save `campaign_memory.json` & `session.json`; leaves game open unless `close_game=true` | `< 0.5 KB` | No |

## MCP Resources & Prompts

`initialize` advertises `tools`, `resources`, and `prompts` capabilities:

- **8 MCP Resources (`resources/list`, `resources/read`)**:
  - `hoi4://digest/slim` (`application/json`) — current slim digest
  - `hoi4://digest/delta` (`application/json`) — minimal delta digest
  - `hoi4://plan/current` (`application/json`) — current strategic plan & schedules
  - `hoi4://briefing/latest` (`text/markdown`) — latest half-month briefing
  - `hoi4://memory/chronicle` (`text/markdown`) — server-verified chronicle & active notes
  - `hoi4://map/theater` (`text/markdown`) — 2D ASCII theater map & quadrant table
  - `hoi4://world/opening` (`text/markdown`) — opening & runtime world intel
  - `hoi4://calc/overview` (`text/markdown`) — quantitative calculator baselines overview
- **4 MCP Prompts (`prompts/list`, `prompts/get`)**:
  - `opening_grand_strategy` — Day-1 global audit and initial dual-cadence plan setup
  - `wartime_frontline_audit` — Theater map, frontline gaps, coastal ports, and ally-call audit
  - `logistics_and_deficit_triage` — Equipment deficits, factory allocation, trade, and supply hubs
  - `loop_recovery_critique` — Structured recovery after `loop_warning` / repeated rejections

## Configuration Examples

Replace `<REPO_ROOT>` with your local clone path (for example `D:\path\to\HOI4-Agent-Bridge`).

### Antigravity (`mcp_config.json`)

```json
{
  "mcpServers": {
    "hoi4-agent-bridge": {
      "command": "python",
      "args": ["<REPO_ROOT>\\tools\\mcp_server.py"]
    }
  }
}
```

### Claude Code / OpenCode

```bash
claude mcp add hoi4-agent-bridge -- python "<REPO_ROOT>/tools/mcp_server.py"
```

### Codex CLI (`~/.codex/config.toml`)

```toml
[mcp_servers.hoi4_agent_bridge]
command = "python"
args = ["<REPO_ROOT>\\tools\\mcp_server.py"]
```

## Safety Boundaries Enforced by the MCP Server

- Strictly structured observations and validated semantic actions only (never screenshots, OCR, `provinces.bmp` pixel parsing, simulated mouse/keyboard, or console cheats).
- Only stages/launches inside `test/reports/` when zero existing `hoi4.exe` processes are running.
- Never terminates external game instances; `hoi4_finish_session(close_game=true)` only closes a private test process spawned by that MCP server.

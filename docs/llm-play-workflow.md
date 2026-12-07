# LLM Play Workflow Improvements

> **Note**: For the newer **Stdio MCP Server** (`tools/mcp_server.py`, 12 tools / 8 resources / 4 prompts, 25 pure-runtime calculators, 9 tactical macros) and **HOI4 `1.20.1.0` full-DLC 151-opcode** live campaigns, see [mcp-server.md](mcp-server.md) and [agent-play-guide.md](agent-play-guide.md). This document covers the standalone external HTTP runner (`tools/watch_llm_play.py` / `tools/llm_player.py`) and shared digest/batch/session layers.

This document describes the token-efficiency, multi-action batching, recovery ergonomics, and closed-loop driver improvements built on top of `tools/player_session.py` and `tools/player_session_recoverable.py`.

All improvements preserve every native safety invariant: structured observation only, singleplayer process/world pinning, `state_revision` / `action_revision` checks, no vision/coordinates/console fallback, and no blind retries on native errors.

## 1. Hierarchical State Digest and Turn Diff (`tools/state_digest.py`)

Full `capture()` payloads for active campaigns typically exceed 300–460 KB (~80K–115K tokens) per turn due to repeated metadata across tech candidates, units, map edges, and save listings.

- `--emit digest` on `PlayerSession` / `RecoverablePlayerSession` writes full `state-NNNN.json` on disk for auditability, while computing and emitting a compact `digest-NNNN.json` (`hoi4-agent-state-digest-v1`).
- `build_digest(state, prev_state=None)` includes:
  - `meta`: world incarnation, `action_revision`, date, country tag/ID, allowed operations.
  - `alerts`: pending events, idle research slots, idle focus, idle civ/mil factories, active battles, units in combat, low-org count.
  - `domains`: compact tables (`research` candidate sorting + unchanged elision when no slot is idle, stripped Paradox `\x11` color tags, prioritized unit rows `[id, prov, dest, str_pct, org_pct, combat, army_id]`, `cached_options` from single-target queries).
  - `diff`: concise turn-to-turn changes (`hours_elapsed`, `focus`, `research_slots`, `civ_free`, `mil_free`, `pp`, `events`, `military` movement/combat deltas).
- `extract_domain_detail(state, domain, filter_id=...)` enables on-demand read-only drilldown into one domain/unit without loading the entire state JSON.

Measured on historical captured snapshots under `test/reports/`:
- `20261110_campaign_1941/player/state-0001.json`: 328,655 bytes -> 13,102 bytes (3.99%), Turn 2 with diff -> 8,974 bytes (2.73%).
- `20261112_campaign_continue/player-attack-cancel/state-0001.json`: 463,188 bytes -> 20,329 bytes (4.39%).

## 2. Batched Multi-Action Turns (`tools/batch_helpers.py`, `tools/player_session.py`)

Routine paused setup (e.g., filling multiple research slots, selecting focus, queuing construction, ending with `time.wait`) previously required one LLM roundtrip and one full 9-domain `capture()` per single action.

- Turns now accept either `"decision": {...}` (existing single-action path) or `"batch": [d1, d2, ...]` (`1..16` items).
- Safety constraints on `"batch"`:
  - `campaign.load` is forbidden inside multi-item batches.
  - Quote/description-dependent operations (`decisions.select`, `military.move`/`attack`, `diplomacy.declare_war`/`justify_state`, `frontline_create`/`offensive_create*`/`army_leader_assign`, `air.assign_region`, `navy.add_fleet_region`) may only run standalone or as batch index `0`, before earlier batch items increment `action_revision`.
  - Terminal operations (`time.wait`, `time.advance`, `military.deploy`, `production.create`, and single-target `*_options` / `decisions.describe` queries) may only appear as the final element of a batch, because creating/deploying lines updates/shifts indices only observed on fresh capture.
  - Before every substep after index 0, `PlayerSession` re-reads live `observe(pid)` (confirming paused singleplayer & same world/session), re-projects snapshot capabilities (`project_snapshot_capabilities`), validates against optimistic intra-batch working deltas (`apply_optimistic_delta`), records contiguous `decision-NNNN.json` / `native-request-NNNN.json` / `receipt-NNNN.json`, and stops cleanly on any wait interruption (`EVENT_REQUIRED` / `ATTENTION_REQUIRED`) or error.
  - Only **one** `capture()` executes after the batch settles, while every dispatched action charges the cumulative action/hour budget identically to single-decision steps.

## 3. Enriched Rejection Feedback and Attention Presets

- `tools/decision_feedback.py` attaches `hint` and `legal_alternatives` (strictly read from the currently captured state) to `previous_rejection` payloads in `RecoverablePlayerSession`, covering revision mismatches, illegal cancels, event choices, popup dismissals (`POPUP_NOT_FOUND_OR_UNAVAILABLE`), focus pre-checks (`FOCUS_NOT_CURRENTLY_SELECTABLE`), advisor appointments (`politics.appoint_advisor`) vs concern/spirit ideas (`politics.select_idea`), law selections, decisions (`decisions.describe` prerequisite), research XOR/threshold exclusions, single-slot `military.order_options` quote mismatches (`ORDER_OPTIONS_REQUIRED_OR_STALE_OR_WRONG_UNIT`), air/navy/army/plan options, trade quotes/contracts, training/deployment lines, supply motorization nodes, production new-total hints (`PRODUCTION_ASSIGN_INSUFFICIENT_FACTORIES`), and partial mid-batch recovery (`completed_in_batch`, `batch_index`, `skipped_remaining`).
- `tools/attention_policy.py` adds `build_attention_config(state, preset=...)` with named presets (`standard`, `combat_watch`, `idle_only`, `minimal`) validated identically against `AttentionPolicy`.

## 4. Pluggable Closed-Loop LLM Driver (`tools/llm_player.py`, `tools/bot_strategy.py`, `tools/watch_llm_play.py`)

`tools/llm_player.py` orchestrates `RecoverablePlayerSession(..., emit="digest")` with:
- Structured JSON system/turn prompt contract + markdown-fence extraction (`extract_json_object`), pre-step decision schema/context validation, defaulted unused `secondary`/zero-param `parameter`, single-slot order-quote preservation guidance, and bounded format retry (`max_format_retries=3`)
- Paradox-style phased strategic advisor (`tools/bot_strategy.py`) embedded into digest `bot_advice` + `military.attack_hints` + `tools/research_observation.py` XOR/saturated-work filtering across `peace_buildup`, `prewar_mobilization`, `active_war`, and `peace_conference`, including industry-first research prioritization, peacetime civilian-factory buildup before military expansion, template-aligned production, and full-selection army organization (`military.army_create_all` -> general assignment -> iterative `military.army_split_half` until within commander capacity -> `military.army_group_create` / `military.army_group_assign` / `military.army_group_leader_assign`, plus `military.leader_promote`)
- Native UI hygiene and leader visibility alignment: `research.close_screen` to dismiss open tech windows once slots are filled, `events.dismiss_popup` to acknowledge/close focus, research-finished, treaty, and war-declaration popups, and `CArmyLeader` trigger/role visibility filtering (`0xc738f0` in `src/plugin/adapter/army_leader_binding.inc`) so hidden characters (such as neutral-only `Mackensen` for 1936 GER) do not appear as selectable marshals
- Automatic `attention_preset` expansion on `time.wait` (`normalize_model_message`)
- Bounded local read-only `inspect` drilldown (`<= 2` per turn, zero game actions spent, capped unfiltered domain slices)
- Pluggable `decide_fn` callback plus stdlib `OpenAICompatibleClient` (env-sourced API key, `max_tokens=8192` default, optional `--reasoning-effort` / `--no-json-mode`, empty/truncated completion retry detection, HTTP error body snippets, non-loopback HTTP SSRF guard, redirect blocking)
- Windowed 1280x720 isolated launcher (`--user-watch` interactive layout and `--keep-open` post-run inspection) and turn streamer (`tools/watch_llm_play.py`) writing `<output>/llm-transcript.jsonl`, `<output>/watch-feed.jsonl`, and `<output>/watch-feed.log`

## 5. Verification Status

- Verified via offline unit and mocked integration suites (`test_bot_strategy.py`, `test_state_digest.py`, `test_episode.py`, `test_player_session.py`, `test_player_session_recoverable.py`, `test_player_session_batch.py`, `test_llm_player.py`, `test_frontlines.py`), plus offline digest compression benchmarks against historical capture artifacts.
- Verified end-to-end live singleplayer 1.19.4 play via `version.dll` proxy (`version_carrier.vcxproj` -> `version_real.dll`) + `hoi4_mod_plugin.dll` + DeepSeek `deepseek-flash` (`session_05`: 40 validated actions across 951 observed hours `1936-01-01 12:00` -> `1936-02-10 03:00`, exercising `research.start`, `focus.select`, `construction.queue`, `production.create`/`assign`, `military.order_options`/`move`, `ATTENTION_REQUIRED` focus completion interrupt, `EVENT_REQUIRED` + `events.choose`, `decisions.describe`, and `campaign.save`; `paused_confirmed=true`, `WM_CLOSE` clean exit `rc=0`).
- Verified multi-phase live campaign (`20261113_full_llm_campaign_v21`, isolated 1.19.4.2 GER 1936) via `tools/watch_llm_play.py` + DeepSeek `deepseek-chat`: 500 validated actions across 15,374 observed hours (`paused_confirmed=true`, `stop_reason=ACTION_BUDGET_EXHAUSTED`, exit `rc=0`, only 7 recoverable mid-batch rejections, zero native errors or research hangs), exercising peacetime buildup, army creation/assignment/training, frontline setup, war justification & declaration against Austria (Turn 120), 124 quoted `military.order_options` -> `military.attack` turns, Austria capitulation & full peace conference (`events.choose` Turn 281, six `peace.select_take_state` picks Turns 282-287, `peace.submit` Turn 288, `peace.done` Turn 289), peacetime transition (`war=False`), and second war justification/declaration/combat vs Czechoslovakia.
- Verified live native popup/screen dismissal, full army organization, and Field Marshal visibility persistence on 1.19.4.2 GER 1936 (`fm_persist_probe` and `--user-watch` run `watch_llm_verify`): `watch_llm_verify` executed 40/40 actions with zero rejections across 1,575h (`1936-01-01` -> `1936-03-08`), grouping 30 divisions via `military.army_create_all`, assigning Bock (`military.army_leader_assign`), splitting via `military.army_split_half` (15+15) and assigning Rundstedt, creating `Army Group 1` with visible Field Marshal Blomberg (`0000014900001269`) persisting across all subsequent ticks, closing the research screen (`research.close_screen`), dismissing the completed Rhineland focus popup (`events.dismiss_popup`), resolving `events.choose`, and taking a decision (`decisions.describe` -> `decisions.select`).
- Verified live native popup/notification/diplomacy-request dismissal, read/polling performance, candidate validation, and PP budgeting on 1.19.4.2 GER 1936: isolated 6,200h native probe ran at `40.5 h/s` (`145.6 ms` full 9-query capture, `13.9 ms` `events.observe`) interrupting on `CFocusFinishedPopUpWindow`, `CResearchFinishedPopUpWindow`, `CPeaceSummaryPopUpWindow`, `CIdeaExpiredNotification`, and `CEventWindow`; `--user-watch` run `watch_llm_v2` executed 120/120 actions across 4,885h (`paused_confirmed=true`, zero native `CONTEXT_UNAVAILABLE` aborts) with 3 `politics.appoint_advisor` appointments, 7 `events.dismiss_popup` dismissals, 5 `events.choose` resolutions, 6 `military.template_update` evolutions, and 0 `diplomacy.improve_relations` calls.
- Optional/broader subsystems not fully exercised in autonomous global WWII play (`air`, `navy`, `trade`, global multi-major war settlement) remain out of complete-game claims (`bridge_project.json` retains `native_backend.autonomous_play_implemented = false` and `agent_runtime.full_autonomous_play_verified = false`).

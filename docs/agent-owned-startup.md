# Agent-owned private startup

> Earlier runs `20261101_agent_owned_startup` and `_2` through `_14` copied
> a stale `launcher-settings.json`: native `gameDataPath` pointed to the older
> `20261025_campaign_load/userdata`, while the bridge's `userdir.txt` pointed
> to the new run. Their gameplay receipts remain historical observations, but
> those runs do **not** demonstrate independent native user-data isolation. A
> save attempt in `_14` wrote a staging file into the older private directory
> and returned `NATIVE_FAILED` when the bridge could not find it in `_14`.
> The corrected launcher synchronizes both paths and has been tested with a
> native save and load; it does not modify the game installation.

## Purpose

The bridge must be able to start and verify a private single-player game itself.
The startup path must not use screenshots, OCR, UI coordinates, simulated input,
or console commands. It starts an isolated host, reads observation-v3, and uses
the typed action protocol for any smoke action.

## Why the earlier handoff was misleading

After the reboot, the game was started by the interactive Windows user account
while the first Codex tool process used a different sandbox
token. The observation mapping ACL intentionally allowed only the game token's
SID, so the sandbox received `BRIDGE_NOT_AVAILABLE` with Win32 error 5. This
was an account-boundary problem, not a missing map, missing scheduler, or a
visual-only limitation.

The current execution host runs as the same interactive account, so the agent
can start the private host and open its mapping directly. A future restricted
host may instead use the user-side probe as an explicit compatibility fallback;
that fallback is not the normal agent-owned path.

## Agent-owned smoke startup

The reproducible self-test is:

```powershell
cd "<REPO_ROOT>"
python .\tools\agent_owned_startup.py
```

The test creates a fresh host under `test/reports`, uses junctions to the
original game data, gives the host a fresh private `userdata` directory, and
copies `version.dll` and `hoi4mcpagent.dll` from this repository's
`build/Release` instead of the potentially stale template host. Both build
artifacts are required; missing artifacts fail before host creation. Before launch,
it makes `launcher-settings.json`'s `gameDataPath` and `userdir.txt` point to
the same fresh directory. Missing or invalid launcher settings fail closed. It
sets:

- `HOI4_AGENT_BRIDGE_READONLY=1` to enable observation publication;
- `HOI4_AGENT_BRIDGE_ACTION_ROOT` to this repository;
- `SteamAppId=394360` and `SteamGameId=394360`;
- `-gdpr-compliant -nolauncher -start_tag=CHI -no-plugin-console`.

After the first observation, the test waits for the action capability catalog
to become available. It then sends exactly one typed `time.advance` action for
one native hour, waits for the post-receipt publication, verifies the native
date transition, and gracefully closes only the process it created.

## Accepted evidence

The earlier one-hour smoke run is recorded at the path below; its native data
directory was not isolated as originally reported, per the warning above:

```text
<REPO_ROOT>\test\reports\20261101_agent_owned_startup_5\startup-result.json
```

The same launcher accepts `--tag`, `--advance-hours`, and `--leave-running`.
For an agent-owned live session, use `--leave-running --advance-hours 0`; the
launcher returns the private host and PID in its JSON result, after which the
agent can call `tools/observe.py`, `tools/episode.py`, and `tools/act.py`.

Observed facts from that run:

- agent-owned PID: `59760`;
- first ready observation: single-player CHI, `1936-01-01 12:00`, paused;
- action capability became available after the initial publication;
- typed action receipt: `status=completed`, `code=OK`;
- native date: raw `60759371` to raw `60759372` (`12:00` to `13:00`);
- post-receipt observation matched raw `60759372` and remained paused;
- process close was graceful, exit code `0`, and no forced termination occurred.

The user-owned process PID `83480` was not touched by that test.

## Corrected native save and load

The corrected launcher was exercised with PID `49528` in private run `_16`.
`launcher-settings.json` and `userdir.txt` both pointed to that run's own
`userdata`. The integration test started `basic_machine_tools`, saved slot 1,
advanced 24 native hours, and loaded the same save. Date and research progress
returned to their saved values; the world incarnation changed from 1 to 2.
A stale world-1 request was rejected with `WORLD_MISMATCH`, and a subsequent
two-hour native wait completed in world 2. The save hash remained unchanged,
and the earlier staging file was verified unchanged during this run.

The tracked integration runner repeated the same sequence on PID `59944` in
run `_17`, also completing successfully. It is invoked with a fresh output
directory inside `test/reports`:

```powershell
python .\test\modules\agent_bridge\verify_agent_owned_save_load.py `
  --output .\test\reports\YOUR_FRESH_PRIVATE_OUTPUT
```

Evidence: `test/reports/20261102_private_userdata_transaction/live-result.json`
and `test/reports/20261102_private_userdata_live_repeat/live-result.json`;
each directory also contains a `player-session/session.json`. The runner uses
predefined integration-test decisions; it is not an autonomous-model-play
acceptance.

`test/reports/20261102_launcher_current_build/live-result.json` records a
later run of the same check using the normal launcher. The actual loaded
private-host DLL paths were enumerated and their hashes matched the current
repository `build/Release` artifacts, rather than the older host template.

## First model-controlled loop

The agent-owned live run `20261101_agent_owned_startup_4` went beyond the
startup smoke action without any visual input:

1. It observed the current CHI catalog and selected the visible focus
   `CHI_three_principles_of_the_people` (`focus=2105`).
2. It observed the research catalog and started `basic_machine_tools`
   (`technology=337`) in slot `0`.
3. It advanced twelve native hours with `time.advance`; the receipt was
   `OK`, the game moved from raw `60759371` to `60759383`, and it paused.
4. It used `time.wait` for six more native hours with an empty attention
   whitelist. The receipt reported `hour_checks=6`, `reason_mask=0`, and the
   game moved to raw `60759389` (`1936-01-02 06:00`) and paused. Research work
   increased from `110000` to `220000`.

The same run also demonstrated the intended attention semantics: CHI has two
research slots, so slot `0` was active but slot `1` was empty. Enabling the
`research_idle` attention bit therefore produced an immediate
`ATTENTION_REQUIRED` with `reason_mask=1`. The structured observation was
consistent with that result; the model must fill the idle slot before asking
for a longer attention-aware wait.

## Longer normal-play loop

The next agent-owned run `20261101_agent_owned_startup_6` used the tracked
launcher and continued with a larger, still bounded model loop:

- selected focus `2105`;
- started research `337` and `370` in the two visible slots;
- queued an industrial complex (`type=20013`) in Zhejiang (`state=596`);
- created the visible artillery line (`equipment choice=5`) and assigned two
  military factories to it;
- waited 24 native hours with research/focus/event attention enabled;
- received `completed/OK`, `hour_checks=24`, `reason_mask=0`;
- observed raw date `60759371 -> 60759395`, research progress `220000` in both
  slots, focus progress `200000`, construction progress `3570000`, and
  artillery output `76950`.

The complete evidence is in:

```text
<REPO_ROOT>\test\reports\20261101_agent_owned_startup_6\REPORT.md
```

## Military attention loop

The following agent-owned run (`20261101_agent_owned_startup_7`) extended the
same model loop into military state and the requested whitelist behavior:

- created an army for one selected own division;
- started normal army training;
- waited with only that division in the attention whitelist, watching
  `organization_below_raw=50000` and `combat=false`;
- native wait stopped after two hour checks with `ATTENTION_REQUIRED`,
  `reason_mask=16`, and the watched unit ID;
- the date moved raw `60759371 -> 60759373`, while the selected division
  organization moved `100000 -> 19993`;
- the model then stopped training for that army, and the final observation
  reported `enabled=false`.

This is the intended scope: unrelated units do not trigger the stop; only a
whitelisted unit condition is considered. Evidence:

```text
<REPO_ROOT>\test\reports\20261101_agent_owned_startup_7\REPORT.md
```

## Long natural GER loop and focus completion

Run `20261101_agent_owned_startup_8` verified a longer decision cycle in an
agent-owned GER game:

- selected `GER_prioritize_economic_growth` and started `basic_machine_tools`;
- waited one natural week (`168` hours), then a further `720` natural hours;
- both waits completed with `reason_mask=0` and paused at the requested bound;
- raw date advanced `60759371 -> 60760259` (`1936-01-01 12:00` to
  `1936-02-07 12:00`);
- the first focus completed, exposing a fresh candidate catalog;
- the model selected `GER_construct_the_reichsautobahn` and filled the newly
  idle second research slot with `construction1`.

No pending event choice appeared in this particular 37-day branch, but the
event attention gate remained enabled throughout. Evidence:

```text
<REPO_ROOT>\test\reports\20261101_agent_owned_startup_8\REPORT.md
```

## Natural event interruption and choice

Run `20261101_agent_owned_startup_9` verified the complete event path in an
agent-owned GER game:

- after a normal focus/research decision, a 720-hour event-aware wait reached
  `1936-01-31 12:00` with no pending event;
- the next 720-hour wait stopped early with `EVENT_REQUIRED` after `182` hour
  checks at `1936-02-08 03:00`;
- the structured event catalog exposed event `17`,
  `Sultanate of Aussa Submits to Italian Demands`, with one legal option;
- the model selected option `0` through `events.choose` and received
  `completed/OK`;
- the next observation reported `pending_count=0`.

Evidence:

```text
<REPO_ROOT>\test\reports\20261101_agent_owned_startup_9\REPORT.md
```

## Diplomacy request and native response

Run `20261101_agent_owned_startup_10` verified a normal diplomatic interaction
without forcing the AI outcome:

- the model observed the current military-access target catalog;
- it selected Italy (`country_id=16`) because the structured row was currently
  requestable;
- `diplomacy.request_military_access` returned `completed/OK` and the bridge
  tracked the request as `pending`;
- after a 24-hour native wait, the same tracked request reported
  `outcome=accepted`, `explicit_access=true`, and `permission_readable=true`;
- the model did not assume acceptance from the request receipt alone.

Evidence:

```text
<REPO_ROOT>\test\reports\20261101_agent_owned_startup_10\REPORT.md
```

## Normal division movement

Run `20261101_agent_owned_startup_11` verified a normal non-combat movement
decision:

- the model read the public ordinary-movement catalog for division
  `000006a400000033` at province `9843`;
- it selected the currently legal adjacent target `11761` and issued
  `military.move` with the full unit identity;
- the model then waited 24 native hours while watching only that division's
  organization/combat whitelist;
- the unit arrived at province `11761`, its movement segment cleared, and its
  strength/organization remained `100000`.

Evidence:

```text
<REPO_ROOT>\test\reports\20261101_agent_owned_startup_11\REPORT.md
```

## Scope limits

This proves agent-owned startup, structured observation, and one typed time
action. It does not yet prove a complete autonomous campaign. The next live
stage is to keep an agent-owned private process open, run the model decision
loop against fresh observations, and verify multiple normal actions plus
natural-hour progression without visual input.

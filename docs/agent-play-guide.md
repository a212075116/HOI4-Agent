# HOI4 MCP Agent 接入与作战操作指南

> **首次帮用户安装或带用户开局？** 请先阅读 [docs/llm-onboarding.md](llm-onboarding.md)：按标准流程完成安装配置，**全程用接地气的大白话沟通**，先请用户二选一「独立沙盒模式 / 接入自己打开的游戏」；**进入游戏推进时间前，还必须主动询问本次游玩目标**（① 顶级高手实战/速通 vs ② 全功能覆盖测试 [TODO：未来支持大 MOD 测试]）及**目标时间前至少要完成的里程碑**，并写入 `hoi4_plan`（绝不把“熬到目标时间”当成跑表任务）。
> **对 HOI4 `1.20.1.0` 玩法不够熟？** 开局前先花 30 秒读 [docs/hoi4-gameplay-primer.md](hoi4-gameplay-primer.md)（核心铁律：严禁为少打断 `time.wait` 塞超前科技、吃核心扩张 > 和平种田、新版学说/MIO/实验设施与贸易止损）。

本指南面向通过 MCP (`tools/mcp_server.py`) 接管《钢铁雄心 IV》单人局的 Agent/LLM，说明连接方式、参数语义、硬门禁与错误恢复方法。

## 1. 连接与 Attach 方式（真机直连 vs 隔离测试）

### 方式 A：`hoi4_attach_session`（接入已在运行的单人游戏）
- 用户已启动真实游戏并选定国家进入单人局后，直接调用 `hoi4_attach_session({})`（或 `host="auto"`；默认 `guard_mode="advisory"`，如需严格门禁可传 `guard_mode="guided"`）。
- MCP 会自动读取游戏目录下 `hoi4mcpagent/bridge.cfg` 与 `test/reports/real_host` 解析 `pid`（当场上仅有一个 `hoi4.exe` 时自动匹配），并在 `test/reports/real_sessions/` 下新建独立会话日志目录，不覆盖正式存档。
- 真机部署脚本：`python tools/deploy_real_game.py --status` / `--deploy` / `--restore`（自动备份原文件并保留一键回滚；切勿在游戏运行中覆盖 DLL，且自动保护原版及第三方系统加载器 DLL 如 `winmm.dll`/`winhttp.dll`/`PDXSDK.dll` 等）。
- 退出会话请调用 `hoi4_finish_session`；真机模式下不要传 `close_game=true`。

### 方式 B：`hoi4_launch_test_game`（启动全新隔离测试局）
- 当场上没有 `hoi4.exe` 时，调用 `hoi4_launch_test_game(run_dir="test/reports/<name>", tag="CHI")`，会暂存隔离 `userdata` 并暂停在开局首日（同样默认 `guard_mode="advisory"`，可选 `"guided"`）。

## 2. 观察、规划与本地化读取（不消耗行动配额）

- **只读查询走 `hoi4_observe_digest` / `hoi4_inspect_domain`**：不要把 `military.observe`、`focus.observe`、`politics.observe` 等 `.observe` 传给 `hoi4_act`。
- `hoi4_observe_digest`：默认 `detail="slim"`（首轮后自动省略未变化的 71 项 `allowed_operations`，附带 `meta.memory_summary` 与 `alerts.loop_intervention`）；传 `detail="delta"` 仅返回极简增量摘要（`meta` + `alerts` + `diff`，省去 `domains` 与静态操作列表）；遇到 `OBSERVATION_STALE_NO_RESEND` 时服务端会自动无重发原地刷新快照并返回 `auto_resynced: true` 与最新 `action_revision`（可直接重发指令，或按需调用 `hoi4_observe_digest(full_refresh=true)`）。
- **运行时本地化与部署态势**：Attach 及每次状态刷新时，服务端自动调用原生 `localization.resolve` 翻译国策、科研、决议、法案、民族精神、装备、学说、国家、阵营及省份/州名；每个集团军均附带 `occupied_states` 与待命/行军/交战计数，战时消化并暴露 `unguarded_enemy_front`（交战敌国接壤的空防省列表）。
- `hoi4_inspect_domain`（只读下钻）：
  - `focus`：`all`（完整国策树）、`tree`、`branch:<root>`、或具体 `focus_key`/`focus_id`（返回前置/互斥/奖励及原生 `focus.describe` 描述文本）。
  - `military`：`front_tactical`（战时零迷雾相邻前线敌格表，含 `visible_enemy_divisions` 与 `empty_walkin` 标记）、`theater_map` / `theater_map:<auto|war|homeland|all>`（纯文本 2D ASCII 战区态势图、东南西北/海外兵力统计表与防线预警 `markdown`）、`frontlines`/`gaps`、`defense`（当前控制州、核心/首都标记与月度必守 `guarded_states`）、`map_graph`、`borders[:TAG]`、`template_calc`、`commanders`、`armies`、`units`、`units:page:<0起>`、`units:unassigned`、`units:moving`、`units:no_order`、`units:army:<n>`。
  - `world`：`summary`、`majors`、`<TAG>`、`all`（含运行时各国意识形态、阵营、民族精神/法案及**静态数值修正**、已解锁科研数量/清单；不含战争迷雾下的敌军部署与库存）。
  - `politics`：`market`（`1.20.1.0` 自动刷新只读 `market.observe`，返回国际军火报价 `offers`、市场准入 `market_access_targets`、租借目标 `lend_lease_targets` 与武官目标 `attache_targets`）、`diplomacy`、`laws`、`advisors`、`ideas`、`decisions`、`autonomy`、`bop`；另有 `designer`、`occupation`、`mio_traits`、`intelligence`。
- `hoi4_briefing`：每半月（每月 1 日 / 15 日）及战时开战/停战状态切换时自动生成；`section="summary"` 始终内嵌全 **25 项**纯实时计算器的紧凑 `optimal_dashboard`（含核心经济/时间/军事键、`force_structure`、`xp`、`aid_market`、`infra_conversion`、`laws`、`logistics`、`fleet_audit`、`occupation_garrison_optimizer`、`peace_conference_optimizer`、`puppet_and_annex_optimizer`、`intel_and_collab_planner`、`mio_and_special_project_planner`、平时 `early_war` 以及战时 `capitulation` 与 `encirclement`）。
- `hoi4_memory`（零行动配额）：双层战役记忆 + 计算器时间表（持久化至 `campaign_memory.json`，重连自动恢复）：`chronicle` 为服务端自动记录的真实状态跃迁，`notes` 为有界战术备忘录，`active_schedules` 自动记录 `hoi4_calculate` 产出的 `key_milestones`（上限 32 条），每次摘要构建自动对已完成国策/已启用法案调和剪枝（`reconcile_schedules`），并在到期/逾期前 14 天通过 `alerts.schedule_milestones_due` 提醒。
- `hoi4_macro`（**9 项**确定性无作弊战术宏）：支持 `dry_run=true` 预览 `planned_steps`，高频多步宏内置单次最终 `capture()` 快通道：
  - `organize_command_hierarchy`（`auto_split_overcap?` 默认 `true`）：自动拆分超 24 师集团军、未编组集团军建群/入群，单次快照批量指派空闲元帅与空闲上将（过滤冷却/伤病）。
  - `garrison_unguarded_ports`（`army_index`, `max_states?`, `settings_mask?`）：为无人驻防沿海港口建立 `area_defense`（默认 `max_states=4`, `mask=6`）。
  - `cover_wartime_frontlines`（`army_indices`）：仅为交战国未覆盖战区创建战线。
  - `dismiss_non_decision_popups`（无参数）：关闭非外交提案类信息弹窗，保留 `can_accept=true` 外交弹窗。
  - `apply_production_plan`（`assignments?` 或 `use_calculator?`, `target_days?`, `priority_weights?`）：按目标工厂配额先减产后增产重排军工产线。
  - `prepare_border_frontline`（`target_tag|target_country_id`, `army_indices`）：单次快照批量面向目标国拉起接壤战线。
  - `assign_air_theater`（`region_id`, `wing_ids`, `missions?`）：为空军联队划定战略空域并启用任务。
  - `tactical_strike_or_exploit`（`target_province` 或 `target_provinces`/`orders` 最多 12 目标 / 24 师、`mode?`、可选 `wait_hours` `1..72`）：单快照多点踩空城/协同强攻，并可同回合直接推进时间返回内联 `wartime_tactical`。
  - `resolve_peace_conference`（`goal?`、`max_rounds?`、`dismiss_popups?`）：一键运行和会计算器、逐轮出价提交、结束和会并关闭非外交弹窗。
- **`hoi4_calculate`（零行动配额，25 项纯实时内存数学与时间优化计算器）**：禁止凭感觉拍脑袋配厂/裁编/定民转军/点超前科研/分战线/改编制/强攻山地/估投降线/选早期扩张目标/刷经验/买军火，遇到定量决策直接调用：
  - 经济、军制与全 DLC：`template_optimizer`、`frontline_allocator`、`combat_whatif`、`production_allocator`、`industrial_planner`、`trade_roi`、`capitulation_planner`（投降线、核心 VP 路线与特殊白和）、`encirclement_planner`（已断联口袋、1–3 格钳形包抄、`elastic_lure_opportunity` 弹性诱敌凹线、`knockout_vp_override` 秒投 VP 优先协同、自身蜂腰预警）、`early_war_roi_planner`、`xp_optimizer`、`aid_and_market_optimizer`、`infrastructure_and_conversion_roi`、`law_tradeoff_calculator`、`supply_logistics_planner`、`equipment_designer_optimizer`、`occupation_garrison_optimizer`、`peace_conference_optimizer`、`puppet_and_annex_optimizer`、`intel_and_collab_planner`、`mio_and_special_project_planner`、`force_structure_optimizer`（#25：按工业 IC 科学三档分级填线师 + 满装主力军配额与装备守恒裁编清单）。
  - 时间与路径优化：`focus_scheduler`、`research_scheduler`、`pp_scheduler`、`war_countdown_planner`，以及 `all_summary`（25 项综合概览）。
  - `hoi4_plan(action="update")` 支持 `focus_queue`（国策完成后自动消弹窗接力）与 `lure_states`（弹性防御诱敌区，豁免失地停表），并附带 `plan_feasibility_check`；`alerts.commander_trait_available`（仅现役统军将领/元帅）与 `alerts.empty_enemy_walkins`（0 敌师空城）在 `delta` 摘要中也直接亮灯。
- **MCP Resources & Prompts**：
  - 8 个只读资源（`resources/read`）：`hoi4://digest/slim`、`hoi4://digest/delta`、`hoi4://plan/current`、`hoi4://briefing/latest`、`hoi4://memory/chronicle`、`hoi4://map/theater`、`hoi4://world/opening`、`hoi4://calc/overview`。
  - 4 个标准工作流提示词（`prompts/get`）：`opening_grand_strategy`、`wartime_frontline_audit`、`logistics_and_deficit_triage`、`loop_recovery_critique`。

## 3. 核心行动参数语义、别名解析、`dry_run` 与 `auto_quote`

- **零成本预演与自动报价**：`hoi4_act` 与 `hoi4_act_batch` 均支持 `dry_run=true`（只做别名解析、合法性校验与 `staff_notes` 预演，不改状态、不耗行动配额；批内前置报价后续动作标记为 `depends_on_prior_step`）。`hoi4_act` 默认 `auto_quote=true`，在缺少/过期时自动安全预取只读报价（`decisions.describe`、`air.region_options`、`navy.fleet_region_options`、`diplomacy.justification_options`、`diplomacy.declaration_options`、`military.army_leader_options`、`military.frontline_options`）并在回执记录 `auto_prefetched_quote`。`hoi4_act_batch` 会自动切分 `military.army_training`、连续 `military.deploy`/`events.accept_popup`/`military.redeploy` 上下文变更动作、分段执行 `time.wait > 720h`，并在 `batch_decision_details` 与 `cached_options.decision_details` 保留全部 `decisions.describe` 结果（即使同批后接 `time.wait`）。
- **语义别名直传**：基于实机目录实时解析，回执附带 `resolved_aliases`（支持 `focus_key`/标题、科研名称、州名与建筑名如 `"civ"`/`"mil"`、装备/产线、法案/顾问/理念、决议 key、国家标签如 `"POL"`、训练模板名、`time.wait` 的 `days`/`"14d"`/`"24h"`、`area_defense_create` 预设 `"ports_vp"`/`"ports_coast_vp"`）。

| 操作 | 参数含义与注意点 |
|---|---|
| `focus.select` | `parameter` 可传整数 `focus` ID，也可直接传国策 `key`/标题字符串（如 `"CHI_subjugate_the_warlords"`）或 `focus_key` |
| `research.start` | `parameter=<slot 0..N>`, `secondary=<candidates[][0] 整数 id 或科研名称>` |
| `production.create` | `parameter=<equipment_choices[][0] 代币或装备名>`, 会占用 1 家空闲军工；返回含 `assigned_factories` 与剩余 `mil_free` |
| `production.assign` | `parameter=<line_index 或装备名>`, `secondary=<新总分配工厂数 0..max_factories>`（上限取自游戏实时 defines，原版默认 150、铁道炮 5；是**替换总量**，非增量；传 `0` 会**直接删除该产线**，严禁保留 0 工厂产线） |
| `construction.queue` / `queue_province` / `cancel` | `queue(state_id 或州名, building_type 或 "civ"/"mil"/"dockyard"/"infra")` 支持州建筑；`queue_province(prov_id, "naval_base"/"bunker"/"coastal_bunker"/"supply_node"/"land_facility"/"naval_facility"/"air_facility"/"nuclear_facility")` 支持省建筑与四大实验设施；`cancel(queue_index, count)`（`count=0` 取消整条） |
| `military.train` | `military.train(template_index_or_name, deployment_province, count=1..64, series=1..99\|"infinite")`：单行内排多师并行×多轮次，且同模板同部署省自动并入既有训练行（不会堆叠多个 1/1 单师行） |
| `trade.import` / `modify` / `cancel` | 基于原生资源缺口（`production.resource_deficits`）与报价表 `trade.offers`/`contracts` 调整战略资源进口 |
| `air.*` / `navy.*` / `supply.set_motorization` | `1.20.1.0` 全量可用：空军联队训练/划区/制空截击、海军舰队划区/巡逻/回港、补给枢纽摩托化等级（`0..2`） |
| `events.accept_popup` / `dismiss_popup` | 对 `can_accept=true` 的外交提案（租借法案、军通、入阵营等，附 `sender_tag`）可用 `accept_popup(id, 0)` 接受或 `dismiss_popup(id, 0)` 拒绝 |
| `military.unit_change_template` / `unit_disband` | `unit=<16位hex>`：`unit_change_template(0, template_index)` 换装新编制；`unit_disband(0, 0)` 解散闲置师回收装备人力 |
| `military.fallback_create` / `area_defense_create` | `fallback_create(army_index, 0, provinces=[...])` 划设二线撤退线；`area_defense_create(army_index, mask_or_preset, states=[...])` 地区守备/守港（`"ports_vp"`/`6` 守港口+胜利点、`"ports_coast_vp"`/`70` 守港口+海岸+胜利点；`states` 支持州名） |
| `peace.select_take_state` / `submit` / `done` | 支持多胜者联军与多轮和会（不限于单胜者或第 0 轮） |
| `diplomacy.call_ally` | `parameter=<ally_country_id 或 TAG>`, `secondary=<enemy_country_id 或 TAG>`，拉拢盟友参战；暂停时 AI 答复异步排队（计入 `pending_call_allies` 并设 48h 冷却），放行推进时间后等待 AI 答复 |
| `diplomacy.improve_relations` / `stop_improving` / `request_military_access` | `1.20.1.0` 已解锁：`parameter=<target_country_id 或 TAG>`, `secondary=0` |
| `diplomacy.send_attache` / `request_market_access` / `request_lend_lease` | `send_attache(target, 0\|1\|'send'\|'recall')`；`request_market_access(target, 0\|1\|'request'\|'revoke')`；`request_lend_lease(donor, 0\|'fuel'\|<archetype_key_or_index>)` |
| `market.purchase` | `parameter=<offer_index 1..256>`, `civs=<1..15>`, `amount=<units>`（自动打包进 `secondary`；`auto_quote=true` 时缺/过期报价会自动调用只读 `market.observe`） |
| `military.frontline_options` / `create` / `delete` | 按战区 `state_names` 与 `uncovered_wartime_options` 优先分配 0 兵力战线；`frontline_delete(army_index, order_id)` 可删除战线、地区守备（`native_type=5`）及撤退线（`fallback=true`）；战前允许先画进攻箭头积攒计划加成（`execution_enabled=false`），仅开战后对真实敌国开启 `plan_enable` |
| `military.redeploy` / `move` / `attack` | `parameter=0`, `secondary=<目标province ID>`, `unit=<16位hex>`；`redeploy` 仅接受静止师（行军中需先 `military.cancel`）且支持任意我方控制陆地省 |
| `military.army_leader_options` / `assign` | 只要集团军 `all_members_owned_flat=true` 即可派将；**禁止重派已任职将领**（触发 `LEADER_ALREADY_ASSIGNED`，否则夺走原司令且导致 ~14 天重部署冷却）；候选表含 `traits`、`timed_traits`、`cooldown_status`、`is_sick`、`is_wounded` |
| `military.army_group_assign` | `parameter=<army_index>`, `secondary=<group_index>`；传 `secondary=0` 可将集团军从当前集团军群移出 |
| `military.army_split_half` | 拆分后集团军 `index` 会重排，请使用回执中 `armies_after_split` 返回的新索引 |
| `military.army_fill` | `parameter=army_index_or_0`, `secondary=max_divisions_to_add_or_0`（`0` 填满空位）：先 `cancel` 未分配且行军中的师，再填入有空位的现有集团军（支持普通战线、撤退线 `fallback` 与地区守备 `area_defense` 集团军），仅当存在标准 `frontline_roots` 战线时自动绑定战线 |
| `military.pull_reserve` | `unit=<16位hex>`, `parameter=<预备集团军index或0>`：取消移动并抽调至预备集团军或后方安全省 |
| `time.wait` | 原生单次上限 720h（`hoi4_act` 支持 `days` / `"14d"` 自动分段，默认 `auto_resolve_flavor_events=true` 自动清纯文本新闻并按 `focus_queue` 接力国策）；战时自动监控 `guarded_states` 及新占领交战前线州（豁免 `lure_states`），回执内联精简 `wartime_tactical` |

## 4. 守护模式（`advisory` 默认 vs `guided` 可选严格门禁）

- **默认 `guard_mode="advisory"`**：仅 `COUNTRY_CAPITULATED` 与 `EVENT_CHOICE_REQUIRED_BEFORE_WAIT` 会硬性拦截 `time.wait`；`CALLABLE_ALLIES_NOT_CALLED`、`NEUTRAL_FRONTLINE`、`PLAN_DEVIATION_WAR_REQUIRES_PLAN_UPDATE`、`WAR_DECLARATION_WITHOUT_FRONTLINE`（同步兼容撤退线与区域守备）及战时对中立目标 `military.plan_enable` 均仅在 `alerts` / `staff_notes` 中非阻塞提示。战前 `military.offensive_create` 积攒计划加成（`PREWAR_OFFENSIVE_PLANNING_ARROW`）在两种模式下均永不拦截。
- **严格 `guard_mode="guided"`**（需在启动/附着时显式传 `guard_mode="guided"` 开启）：启用以下前置门禁（`CALLABLE_ALLIES_NOT_CALLED` 与 `NEUTRAL_FRONTLINE` 在两种模式下均永不拦截）：
1. `EVENT_CHOICE_REQUIRED_BEFORE_WAIT`：存在待选事件，必须由模型调用 `events.choose` 做出选择。
2. `TERRITORY_LOST_FRONTLINE_REVIEW_REQUIRED`：敌军新占我方 `guarded_states` 必守州内的控制省（未选进 `guarded_states` 的州失地仅记入日志、不拦截）；二选一解除：直接执行调兵/改线/进攻指令，或先查 `frontlines`/`borders:<TAG>` 再更新 `hoi4_plan(military_and_frontline_plan=...)`。
3. `DEFENSE_STATE_PLAN_REQUIRED`：战时每 30 天（720h）问询一次哪些州需全守（模型也可随时主动调用 `hoi4_plan(guarded_states=[...])` 修改；传 `[]` 表示本月不设失地中断）。校验规则：**从本土核心出发所选州必须连贯，中途漏选断链的核心州保留，非核心断链州自动剔除**（通过 `dropped_states` 反馈）。
4. `UNASSIGNED_FRONTLINE_WHILE_WAR_SECTOR_UNCOVERED`：交战中仍有 `wartime_front_sectors` 未分配集团军，同时有闲置未划战线且 `>=2` 师的集团军。
5. `ARMY_GROUP_REQUIRED_BLOCKS_TIME_WAIT` / `UNASSIGNED_COMMANDER_BLOCKS_TIME_WAIT` / `ARMY_OVER_CAP_BLOCKS_TIME_WAIT`：军团指挥架构与满编调剂。
6. `DIVISIONS_WITHOUT_ORDERS_BLOCK_TIME_WAIT`：战线集团军内有师未领任何指令，用 `military.plan_assign` 绑定战线或 `military.pull_reserve` 撤至预备队。
7. `UNRESOLVED_SETUP_ALERTS_BLOCK_TIME_WAIT` / `BRIEFING_UNREAD_BLOCKS_TIME_WAIT` / `FULL_BRIEFING_REQUIRED_BEFORE_PLAN_REVIEW` / `PLAN_DEVIATION_*` / `WAR_DECLARATION_WITHOUT_FRONTLINE` / `OFFENSIVE_TARGET_NOT_AT_WAR`：闲置民工/军工/未编入师、半月简报未读、重大国策/战争偏离、无防线宣战及对中立目标开启进攻计划门禁。

## 5. 常见错误码恢复速查

| 错误码 / 状态 | 根因 | 处理方式 |
|---|---|---|
| `HOST_PROCESS_GONE` | 被附着游戏进程已关闭或重启 | 调用 `hoi4_finish_session` 后重新 `hoi4_attach_session` |
| `WORLD_NOT_LOADED_OR_IN_MAIN_MENU` | 游戏仍在主菜单/加载界面，未进世界 | 在游戏内载入单人存档并取消主菜单后再附着 |
| `OBSERVATION_STALE_NO_RESEND` | 本地快照落后于实机 `action_revision` | 服务端已安全原地刷新（`auto_resynced: true`，不重发原动作），直接重发指令即可（或调 `hoi4_observe_digest(full_refresh=true)` 复核） |
| `LEADER_ALREADY_ASSIGNED` | 目标将领已在带另一集团军/军群（会触发 ~14 天重部署冷却并使原部无司令） | 仅从 `free_candidates` 选择未任职将领（或显式先 `secondary=0` 卸任） |
| `ARMY_ASSIGN_UNIT_MOVING_CANCEL_FIRST` | 目标师正在行军，原版禁止直接换编 | 先 `military.cancel(unit=...)`（或直接用 `military.army_fill`） |
| `ARMY_ASSIGN_UNIT_IN_COMBAT` | 目标师处于交战中，禁止直接改编 | 等待战斗结束、改用 `order_options`+`move` 脱离接触，或对未编组师用 `army_create(0,0,unit=...)` 单独成军 |
| `TIME_WAIT_HOURS_OUT_OF_RANGE_1_720` | 传给 `time.wait`/`time.advance` 参数越界 | `time.advance` 限 1..24；长等待走 `hoi4_act(operation="time.wait")` |
| `GAME_HOUR_BUDGET_EXCEEDED` | 请求推进小时超过剩余预算 | 按提示中的 `allowed_hours` 缩小参数或结束会话 |
| `loop_warning` / `alerts.loop_intervention` | 重复被拒（>=2次同参）、0h `time.wait` 空转、将领/产线反复重配或同日停滞 | 立即停止重复参数；按 `critique_hint` 调用 `hoi4_observe_digest(full_refresh=true)`、清阻塞门禁或使用 `loop_recovery_critique` 提示词排查 |

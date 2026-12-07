# 非视觉 Agent 架构

> 当前版本基线：Hearts of Iron IV **`1.20.1.0`** 全 DLC 实机已打通（`151` 个原生操作码、`12` 个 MCP 工具、`25` 个纯运行时数学计算器、`9` 个无作弊战术宏），严格执行非视觉、非作弊、零战争迷雾与单人局隔离边界。

## 1. 端到端闭环

```text
HOI4 (1.20.1.0)
  └─ version.dll 载体 -> hoi4mcpagent.dll (原生适配层, 151 opcodes, 主线程调度)
       ├─ 只读共享内存快照 (observation v3: session / world / state_revision / action_revision / date / capabilities)
       └─ 原子文件请求/回执 (action_protocol v1/v2, 72B full-unit-id, 严格版本与修订号校验)
            ↓
Python 运行时层 (tools/)
  ├─ episode.py / player_session_recoverable.py / batch_helpers.py (9 域捕获、单快照批处理、可恢复本地反馈)
  ├─ state_digest.py / theater_map.py / map_and_tree_intel.py (slim/delta 摘要、ASCII 战区图、空城/特质告警)
  ├─ hoi4_calculators.py (25 项纯运行时数学/时间/经济/军事计算器，零磁盘扫描、零战争迷雾)
  ├─ strategic_planner.py / campaign_memory.py / loop_detector.py (双节拍规划、focus_queue、lure_states、两层记忆)
  └─ mcp_server.py (Stdio MCP Server: 12 工具 / 8 资源 / 4 提示词) & mcp_macros.py (9 个战术宏)
            ↓
外部 AI Agent / LLM (Antigravity / Claude Code / Codex / OpenCode / OpenAI-Compatible API)
```

严禁截图、OCR、图像识别、屏幕坐标点击或键鼠自动化旁路；缺接口即明确报告能力不可用，绝不回退视觉或用控制台作弊替代真实决策。

## 2. 分层职责与核心契约

1. **原生适配层（`src/carrier/`、`src/plugin/`）**：
   - `version.dll` 代理载体转发原版 `version_real.dll` 并按配置加载 `hoi4mcpagent.dll`；未知游戏构建按映像 SHA-256 严格 fail-closed 关闭功能组。
   - 主线程帧钩子发布一致快照，仅在暂停的单人局世界通过游戏原生命令工厂与 `Check`/`Execute` 派发语义动作，并内置读档世界代数（`world.incarnation`）失效保护。
   - **零战争迷雾边界**：除公开地图/公开账本与我方单位直接相邻边界格的可见敌师数（`visible_enemy_divisions`，等同人类屏幕直接可见信息）外，绝不读取隐藏后方敌军。
2. **协议与会话层（`tools/observe.py`、`tools/act.py`、`tools/episode.py`、`tools/player_session_recoverable.py`）**：
   - 观察包含协议版本、会话 ID、世界代数、国家 ID、游戏日期（原版 `1..24` 时制）、`state_revision`、`action_revision` 与实时 `capabilities.allowed`。
   - 行动仅接受类型化操作码与校验参数（64 位完整部队 ID），单批最多 16 步且支持单次最终 `capture()` 优化；`time.wait` 支持原生小时级事件/国策/科研/失地中断。
3. **摘要、计算器与控制层（`tools/mcp_server.py`、`tools/state_digest.py`、`tools/hoi4_calculators.py`、`tools/mcp_macros.py`）**：
   - 将单回合 `300–460 KB` 原始快照压缩至 `<1.5 KB` 回执、`~0.5–1 KB` `delta` 摘要或 `~3–5.5 KB` `slim` 摘要，战时 `time.wait` 回执直接内联精简 `wartime_tactical`。
   - 提供 `advisory`（默认，仅待选事件与投降阻塞推进，其余以 `staff_notes` 非阻塞提示）与 `guided`（可选严格规划/防线门禁）两种守护模式。
   - **25 项纯运行时计算器**与 **9 个确定性战术宏**均严格基于实时内存状态，不读游戏脚本文件、不透视战争迷雾、不绕过游戏规则。

## 3. 部署与数据隔离

- 仓库构建产物统一输出到 `build/Release/`（`version.dll`、`hoi4mcpagent.dll`），不会自动覆盖游戏安装目录。
- 隔离测试局通过 `tools/prepare_test_host.py` / `tools/agent_owned_startup.py` 在 `test/reports/` 下生成独立 `userdata` 与目录联结；真机部署必须经 `tools/deploy_real_game.py --deploy` 先完整备份并保留 `--restore` 一键回滚，严禁触碰受保护的原生/第三方加载器文件。
- 存档隔离：仅允许写入 `AB*.hoi4` 槽位，严禁覆盖正式存档或自动存档；交由用户观战期间严禁擅自关闭外部游戏进程。

## 4. 详细子系统文档索引

- **MCP 与接入**：[MCP 服务总览](mcp-server.md)、[Agent 接入与操作指南](agent-play-guide.md)、[独立 HTTP 驱动与闭环工作流](llm-play-workflow.md)
- **核心原生接口**：[时间与守卫等待](native-time-wait.md)、[科研](research-actions.md)、[建设](construction-decision-info.md)、[生产与效率](production-efficiency.md)、[资源与贸易](trade-contracts.md)、[政治与法案](law-effects.md)、[事件与弹窗](event-choices.md)
- **军事与作战**：[完整部队身份](full-unit-identity.md)、[普通军事指令](ordinary-military-orders.md)、[战线与进攻规划](offensive-planning.md)、[计划分配](plan-assignment.md)、[补给与摩托化](supply-motorization.md)、[空军任务](air-missions.md)、[海军与母港](navy-home-return.md)
- **边界与生命周期**：[读档边界](load-boundary.md)、[战局保存与恢复](campaign-load.md)、[中断时序](interruption-timing.md)

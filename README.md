# HOI4-Agent-Bridge

[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE)

> **Non-Vision, Non-Cheat, Structured State & Semantic Action Bridge + MCP Server for Hearts of Iron IV (`1.20.2.0` / `1.20.1.0` Full-DLC)**
>
> 让大模型 / AI Agent 仅通过**游戏内部结构化状态观察**与**经原生校验的语义行动接口**自主游玩《钢铁雄心 IV》单人局——**零截图、零 OCR、零键鼠模拟、零控制台作弊、零战争迷雾透视**。
>
> **纯源码仓库 + GitHub Releases 自动预编译**：Git 源码树仅包含可复现构建的 C/C++ 与 Python 源代码、运行时符号配置及离线单元测试，**不含任何提交入库的二进制、反编译文件、IDA/虚表转储或游戏二进制资产**；免装 VS 的预编译 DLL 包仅在 GitHub Actions 通过 11/11 全量门禁后自动发布至 **Releases**。

---

> [!IMPORTANT]
> **如果你是 AI / LLM，正在帮用户安装或上手本项目**：请先完整阅读 **[docs/llm-onboarding.md](docs/llm-onboarding.md)** 与 **[docs/hoi4-gameplay-primer.md](docs/hoi4-gameplay-primer.md)**。
> 务必按标准步骤完成安装（不擅自动用户游戏目录），**全程用接地气的大白话指导用户**；安装配置好后，先讲明白「**独立沙盒环境（默认隔离局）**」和「**连上用户自己打开的游戏 / 存档（真机观战）**」的区别并请用户二选一；**开玩推进时间前还必须主动询问本次游玩目标**（顶级高手实战/速通模式 vs 全功能测试模式 [TODO：后续支持大型 MOD 测试]）及**截止时间前至少要完成的里程碑**——绝不能把「熬到目标时间」当成跑表任务！

## 核心特性一览

| 层级 | 核心能力 | 当前实机状态 |
| :--- | :--- | :--- |
| **原生游戏桥接（C/C++ x64）** | `version.dll` 代理载体 + `hoi4mcpagent.dll` 原生适配层，主线程安全派发 **151 个操作码**（`action_protocol.h`），只读共享内存快照 v3 + 原子文件回执 | HOI4 **`1.20.2.0`** 实机双套件验收通过（向下兼容 `1.20.1.0` 全 DLC；未知版本按映像 SHA-256 严格 fail-closed） |
| **Stdio MCP Server（纯标准库）** | [tools/mcp_server.py](tools/mcp_server.py) 提供 **12 个 MCP Tools**、**8 个只读 Resources**、**4 个 Prompts**；无需外部 API 密钥即可直连 Antigravity / Claude Code / Codex / OpenCode | 单回合回执 `< 1.5 KB`、`delta` 摘要 `~0.5–1 KB`，战时 `time.wait` 内联 `wartime_tactical` |
| **纯运行时数学计算器** | **25 项纯实时内存计算器**（零磁盘扫描、零战争迷雾）：经济/民转军、产线配厂、模板/双轨主力与填线裁编（`#25`）、包饺子与弹性诱敌、最快打投、全 DLC 治理 | `hoi4_calculate` 零行动配额调用；`alerts.recommended_calculators` 高信噪比主动推荐 |
| **确定性无作弊战术宏** | **9 个战术宏**（支持 `dry_run=true` 预演）：单快照 1 回合多点闪击+推进（`tactical_strike_or_exploit` 最高 24 师 / 12 目标）、一键和会收尾（`resolve_peace_conference`）、自动拆军编组等 | 关键多步宏与 `unit_disband` 批处理统一单次最终 `capture()`，将操作链路压缩 5–8× |
| **长周期战略与防死循环** | 双节拍 `hoi4_plan`（180 天全局 + 自定义节点、`focus_queue` 弹窗自动续跑、`guarded_states` / `lure_states` 弹性诱敌）、双层 `hoi4_memory`、`LoopDetector`、半月战报与 ASCII 战区图 | 默认 `guard_mode="advisory"` 非阻塞提醒，可选 `guard_mode="guided"` 严格门禁 |
| **独立 HTTP 驱动（备选）** | [tools/watch_llm_play.py](tools/watch_llm_play.py) + [tools/llm_player.py](tools/llm_player.py) 面向任意 OpenAI-Compatible API 的有界闭环驱动与观战模式 | 已在 `1.19.4.2` 隔离战局跑通 500 步 / 15,374 游戏小时多战与和会 |

---

## 硬边界与安全原则

1. **严格非视觉（No Vision）**：严禁使用截图、OCR、图像识别、屏幕坐标或键鼠 UI 自动化；缺失原生接口时明确返回能力不可用，绝不回退视觉。
2. **严格非作弊（No Cheats）**：全部行动调用游戏原生命令工厂与 `Check`/`Execute` 校验，按原版规则消耗政治点/经验/装备/人力与自然时间，不以控制台指令替代决策。
3. **零战争迷雾（Zero Fog-of-War Peeking）**：除公开地图、公开世界账本以及**直接紧邻我方驻军边界格**的可见敌师数（`visible_enemy_divisions`，等同人类玩家在屏幕上肉眼所见）外，绝不读取隐藏后方敌军部署或敌国库存。
4. **单人局与存档隔离**：仅允许单人局运行，多人模式永久禁用；隔离存档仅写 `AB*.hoi4`，严禁覆盖正式存档或自动存档；真机部署通过 `tools/deploy_real_game.py` 自动备份原文件并保留一键 `--restore` 回滚。

---

## 系统架构

```text
Hearts of Iron IV (1.20.2.0 / 1.20.1.0, Singleplayer)
  └─ version.dll (proxy -> version_real.dll) -> hoi4mcpagent.dll (151 native opcodes)
       ├─ Read-Only Shared Memory Snapshot v3 (session / world / date / revision / capabilities)
       └─ Atomic Request/Receipt IPC (64B/72B typed protocol, main-thread native dispatch)
            ↓
HOI4-Agent-Bridge Python Runtime (stdlib-only, tools/)
  ├─ Session & Batching : observe.py, act.py, episode.py, player_session_recoverable.py, batch_helpers.py
  ├─ Perception & Intel : state_digest.py, theater_map.py, map_and_tree_intel.py, world_intel.py
  ├─ Math & Planning    : hoi4_calculators.py (25 calculators), strategic_planner.py, campaign_memory.py
  └─ Agent Interfaces   : mcp_server.py (12 tools / 8 resources / 4 prompts, 9 macros) | watch_llm_play.py
            ↓
AI Agent / LLM Client (Antigravity / Claude Code / Codex CLI / OpenCode / OpenAI-Compatible API)
```

更多架构、新手引导、玩法铁律与自动化双测试套件见 [docs/llm-onboarding.md](docs/llm-onboarding.md)、[docs/hoi4-gameplay-primer.md](docs/hoi4-gameplay-primer.md)、[docs/architecture.md](docs/architecture.md)、[docs/mcp-server.md](docs/mcp-server.md)、[docs/agent-play-guide.md](docs/agent-play-guide.md) 与 [docs/automated-testing-suites.md](docs/automated-testing-suites.md)。

---

## 已覆盖的 `1.20.2.0` / `1.20.1.0` 全 DLC 能力矩阵

- **基础治理与经济**：科研查询/开启/替换/关窗、国策树解析/选定/自动排队续跑、民/军/船坞/基建/省建筑/铁路建设与取消、装备生产线创建/分配/换型保效率/转产、资源贸易合同管理、政治法案/顾问/理念/决议、国家燃油与补给枢纽摩托化。
- **陆海空军事与战时微操**：64 位完整部队 ID、编组/对半拆军/元帅集团军群/将领派驻与特质学习（`military.leader_learn_trait`）、指挥官技能（`force_attack` / `last_stand` / `staff_office_plan`）、战线/进攻线/指定师进攻/二线撤退线/守港区域防御、0 经验复制模板/改编制/裁师/训练与部署、零迷雾相邻边界 `visible_enemy_divisions`、全 18 位空军任务与转场/部署/解散、全 10 任务海军与交战/维修/改装/造船。
- **全 DLC 扩展系统**：
  - **NSB / BBA / MTG**：装备设计器观察与变体创建（`equipment.designer_observe` / `create_variant`）、权力平衡（BoP）与完整和会条款/叠加项（`peace.select_action` / `submit` / `done` / `pass`）。
  - **LaR**：占领抵抗度/顺从度法案与驻军模板、情报机构创建/升级/招特工/派任务/行动与密码破译激活。
  - **AAT / GdW / TfV**：军工组织（MIO）特质树与政策、国际军火市场观察/采购/出售、特殊项目设施与立项、傀儡自治度升降/吞并/释放国家、武官/志愿军/租借法案与阵营外交。
- **25 项纯运行时数学计算器**：`template_optimizer`、`frontline_allocator`、`combat_whatif`、`production_allocator`、`industrial_planner`、`trade_roi`、`focus_scheduler`、`research_scheduler`、`pp_scheduler`、`war_countdown_planner`、`capitulation_planner`、`encirclement_planner`（含 `elastic_lure_opportunity` 弹性诱敌与 `knockout_vp_override`）、`early_war_roi_planner`、`xp_optimizer`、`aid_and_market_optimizer`、`infrastructure_and_conversion_roi`、`law_tradeoff_calculator`、`supply_logistics_planner`、`equipment_designer_optimizer`、`occupation_garrison_optimizer`、`peace_conference_optimizer`、`puppet_and_annex_optimizer`、`intel_and_collab_planner`、`mio_and_special_project_planner`、`force_structure_optimizer`（`#25` 主力军 + 工业分级填线师裁编精简）。
- **9 项确定性战术宏**：`organize_command_hierarchy`、`garrison_unguarded_ports`、`cover_wartime_frontlines`、`dismiss_non_decision_popups`、`apply_production_plan`、`prepare_border_frontline`、`assign_air_theater`、`tactical_strike_or_exploit`（支持多目标单快照 + `wait_hours` 1 回合循环）、`resolve_peace_conference`。

---

## 快速开始

### 1. 环境要求

- **操作系统**：Windows 10/11 x64
- **游戏版本**：正版《钢铁雄心 IV》（当前全量原生偏移适配目标为 **`1.20.2.0`**，同时向下兼容 **`1.20.1.0`**）
- **运行库**：Microsoft Visual C++ 2015–2022 Redistributable (x64)（通常已随 Steam 安装）
- **编译环境**（仅从源码自行编译原生 DLL 时需要）：Visual Studio 2022（`v143` 工具集）、Windows SDK 10.0
- **Python**：Python 3.11+（MCP Server 与全部 25 个计算器均为**零第三方依赖纯标准库**）

### 2. 获取原生 DLL（预编译 Release 或源码编译）

**方式 1 — 免装 Visual Studio（推荐，使用 GitHub Releases 预编译包）**

1. 从 GitHub **Releases** 下载对应 `HOI4 1.20.2.0` 的 `HOI4-Agent-<tag>-win64-hoi4-1.20.2.0.zip` 与 `SHA256SUMS.txt`（由 GitHub Actions 通过 11/11 全量门禁后自动构建，附公开构建日志与 Build Provenance Attestation）。
2. 核对 SHA-256 后将 zip 解压到本仓库根目录，产物会自动落位至 `build/Release/version.dll` 与 `build/Release/hoi4mcpagent.dll`，可直接衔接下方 `deploy_real_game.py --deploy`。
3. 未签名的 `version.dll` 代理加载器 + MinHook 可能被 Windows Defender 误报；若介意请直接采用下方方式 2 从源码自行编译。

**方式 2 — 从源码编译原生 DLL 与全量自检**

```powershell
# 编译 Release x64（产物输出至本仓库 build/Release/，不触碰游戏目录）
msbuild hoi4mcpagent.sln /p:Configuration=Release /p:Platform=x64

# 一键运行全部离线校验（check_project 429 项 + 协议 SSOT + 1.20.x/MCP 契约 + 全部 770+ 单元测试 + 19 项顶层契约测试 + ASCII/RVA/文档规范）
python tools/verify_all.py

# 如需连同 MSBuild Release x64 编译及原生 C/C++ 夹具一并验证（共 11 项门禁）：
python tools/verify_all.py --build
```

### 3. 配置 MCP Server（推荐接入方式）

将下方 `<REPO_ROOT>` 替换为本仓库本地绝对路径（若本仓库不在 HOI4 安装目录内，建议同时配置环境变量 `HOI4_GAME_DIR`；完整安装与带玩引导见 [docs/llm-onboarding.md](docs/llm-onboarding.md)）：

**Antigravity (`mcp_config.json`)**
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

**Claude Code / OpenCode**
```bash
claude mcp add hoi4-agent-bridge -- python "<REPO_ROOT>/tools/mcp_server.py"
```

**Codex CLI (`~/.codex/config.toml`)**
```toml
[mcp_servers.hoi4_agent_bridge]
command = "python"
args = ["<REPO_ROOT>\\tools\\mcp_server.py"]
```

### 4. 运行方式

- **方式 A — 隔离测试局（自动建独立 `userdata`）**：确保无外部 `hoi4.exe` 运行，让 Agent 直接调用 `hoi4_launch_test_game(run_dir="test/reports/my_run", tag="CHI")`。
- **方式 B — 接入真实单人局观战（安全备份部署）**：
  ```powershell
  # 1. 游戏未运行时先备份并安全部署（自动保护原版及第三方系统加载器 DLL）
  # 若本仓库克隆在 HOI4 目录之外，请通过 --game 指定游戏目录（或设置环境变量 HOI4_GAME_DIR）：
  python tools/deploy_real_game.py --game "C:\Program Files (x86)\Steam\steamapps\common\Hearts of Iron IV" --deploy
  python tools/deploy_real_game.py --game "C:\Program Files (x86)\Steam\steamapps\common\Hearts of Iron IV" --status
  # （若本仓库直接位于 HOI4 根目录内，可省略 --game 参数）

  # 2. 正常启动 HOI4 进入单人局并暂停，随后让 Agent 调用 hoi4_attach_session(host="auto")

  # 3. 随时可一键还原原始文件
  python tools/deploy_real_game.py --game "C:\Program Files (x86)\Steam\steamapps\common\Hearts of Iron IV" --restore
  ```

---

## 实机验证记录与诚实边界

- **已验证实机证据**：
  - **HOI4 `1.20.2.0` 自动化双套件实机验收**：已适配全部 1,105 个原生 RVA 与 `1.20.2.0` 新增 `EEquipmentStat::max_strength_factor` 带来的 `+8B` 装备/模板/船体结构体偏移；**套件一（全功能摸底）** 实测 `PASS=123`（活跃 DLC 134 项中 91.8%）| `DLC_NOT_ACTIVE=16/16` fail-closed | **`FAIL=0`** | `26/26` 计算器 | `9/9` 战术宏 | `4/4` 边界探测；**套件二（零作弊排列组合暴力测试）** **`PASS`**（0 崩溃、`53` 项操作码、`77/77` 链路、`43/43` 四层 Oracle、纯逻辑极速泵 `3.06–3.16 天/秒`）。
  - **HOI4 `1.20.1.0` 全 DLC 真机（CHI）**：通过 Stdio MCP Server 连续多轮游玩至 **`1937-10-20`**，完整跑通裁编精简（85→45 满装师）、`visible_enemy_divisions` 空城闪击（10 天打投鲁系 SND、收编两广 GDC、打投冀察 HBC 及多轮和会）、将领特质学习、全 DLC 19 类原生写操作复核，并转入抗战防线微操与战时经济切换。
  - **HOI4 `1.19.4.2` 隔离实机（GER）**：通过独立 HTTP 驱动连续完成 **500 次有效行动 / 15,374 游戏小时**，打赢奥地利战争、完成多轮和会并开启第二场对捷克战争。
  - **自动化回归**：离线单测 **770+ 项**、顶层契约脚本 **19/19**、项目静态不变量 **429/429** 通过。
- **尚未宣称完成的边界**：
  - 尚未宣称完整二战全球多大国终局通关或海空大规模协同会战全覆盖；
  - 1.20.1.0 仍有三项细粒度原生写入待后续实机验证后再开放：给科研槽直接挂 MIO（`CSetIndustrialOrganisationTaskCommand`）、招募新科学家（`CRecruitScientistCommand`）及新版阵营目标/规则系统（`NFactions::CAddFactionGoalCommand` 等；目前仅绑经典 7 项阵营外交）；
  - 返回主菜单完全卸载重开的生命周期仍未全部验收；
  - 每次 HOI4 大版本更新后需重新核对 `src/plugin/adapter/` 映像哈希与符号绑定（未知版本自动 fail-closed）；
  - 多人联机永久禁用。

---

## 仓库目录结构

```text
HOI4-Agent/
├─ hoi4mcpagent.sln        # Visual Studio 2022 解决方案（编译 version.dll 与 hoi4mcpagent.dll）
├─ protocol/
│  └─ operations.json      # 1..151 操作码单一真相源（自动生成 C 头文件并驱动 Python 侧）
├─ src/
│  ├─ carrier/             # version.dll 代理加载载体源码
│  └─ plugin/              # hoi4mcpagent.dll：agent_bridge 协议层 (opcodes_gen.h) + adapter 适配层 (version_profile.inc / offsets_1201.h) + MinHook
├─ tools/
│  ├─ mcp_server.py        # Stdio MCP Server 主入口（配合 mcp_schemas / mcp_fast_batch / mcp_wait_loop）
│  ├─ mcp_macros.py        # 9 个确定性无作弊战术宏
│  ├─ hoi4_calculators.py  # 25 项纯运行时数学计算器路由与各专题计算器模块
│  ├─ state_digest.py      # 分层状态摘要（slim/delta）与战时前线表
│  ├─ strategic_planner.py # 双节拍战略规划、focus_queue、guarded_states / lure_states
│  ├─ gen_protocol.py      # 协议单一真相源校验与 C 头文件生成器（配合 op_registry.py）
│  ├─ verify_all.py        # 统一 11 项工程验证门禁脚本
│  ├─ adapt_game_version.py # 版本一键迁移、离线字节见证预检与 bindings/<sha>.vprofile 生成器
│  ├─ fast_adapt_pipeline.py # 端到端极速适配 + 多进程并行双套件实机验收流水线
│  ├─ package_release.py   # Release 预编译 DLL 确定性打包与零路径泄漏校验脚本
│  ├─ deploy_real_game.py  # 真机安全备份、部署与一键 --restore 回滚脚本
│  └─ watch_llm_play.py    # 独立 OpenAI-Compatible API 闭环驱动与观战脚本
├─ test/modules/agent_bridge/ # 770+ 离线单元测试与原生 C/C++ 夹具测试
├─ bindings/               # 按映像 SHA-256 隔离的运行时符号与版本配置表 (.symbols/.registry/.vprofile)
├─ docs/                   # 架构、MCP 指南、路线图与各子系统验收文档（每篇 <=300 行）
├─ bridge_project.json     # 机器可读的禁视觉/安全边界与能力声明
├─ AGENTS.md               # 开发与游玩边界规范
└─ LICENSE                 # GNU General Public License v3.0
```

---

## 第三方组件与免责声明

- **第三方依赖**：本仓库在 `src/plugin/SDK_RVA/minihook/` 中包含 [MinHook](https://github.com/TsudaKageyu/minhook)（**BSD 2-Clause License**，Copyright © 2009–2017 Tsuda Kageyu / Copyright © 2008–2009 Vyacheslav Patkov，与 GPL-3.0 兼容），原始许可证保留在 [src/plugin/SDK_RVA/minihook/LICENSE.txt](src/plugin/SDK_RVA/minihook/LICENSE.txt)。
- **免责声明**：本项目仅用于单人模式下的 AI Agent 规划研究、游戏接口工程与自动化评测。本项目**与 Paradox Interactive 无任何官方关联**，不包含任何游戏受版权保护的资产、反编译代码、二进制文件或第三方破解组件，且严禁用于多人联机作弊。

## License

本项目自有代码采用 **[GNU General Public License v3.0 (GPL-3.0)](LICENSE)** 协议开源；任何基于本项目的修改或再分发须继续遵循 GPL-3.0 协议并公开对应源代码。仓库内第三方库 MinHook 继续保留其原有的 **BSD 2-Clause License**。

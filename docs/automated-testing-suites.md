# 自动化实机测试双套件与纯逻辑极速模拟（HOI4 1.20.2.0 / 1.20.1.0）

本文档说明仓库内面向 `HOI4 1.20.2.0`（向下兼容 `1.20.1.0`）的**纯逻辑极速推演引擎（Fast-Sim）**及两套职责严格分离的真机自动化测试套件：

1. **套件一（[tools/capability_audit.py](../tools/capability_audit.py)）—— 作弊式全功能摸底测试**：通过测试专用控制台侧通道快速构造全场景（战争、和会、附庸、科研设施、装备变体等），逐一实机检验全部 150 个命名原生操作码、25 项计算器、9 项战术宏与非法边界拒收，自动输出《全功能摸底报告》（`capability_audit_report.md` / `.json`）。
2. **套件二（[tools/brute_force_test.py](../tools/brute_force_test.py)）—— 零作弊排列组合暴力测试**：严格 **0 作弊**（禁用控制台侧通道），在 `Fast-Sim` 加速下跨系统排列组合执行真实合法链路，通过四层 Oracle 断言证明「读后写一致性、资源/工厂/时间守恒、物理上界防捷径、与正常游玩等价」，并预留 `--mod` 参数以支持后续大型 MOD 自动化测试，自动输出《暴力测试报告》（`brute_force_report.md` / `.json`）。

---

## 1. 安全隔离红线（绝不污染正常游玩与 MCP）

| 机制 | 实现位置 | 硬隔离条件 | 对正常玩家 / MCP 影响 |
|---|---|---|---|
| **纯逻辑极速泵（Fast-Sim）** | `src/plugin/adapter/test_fastsim_and_fixture.inc` | 必须同时满足：`1.20.2.0` / `1.20.1.0` 精确映像 SHA-256 + `hoi4.exe` 位于 `\test\reports\` + 显式环境变量 `HOI4_AGENT_TEST_FASTSIM=1` | **0 影响**（真机部署与默认隔离局永久关闭） |
| **测试专用控制台侧通道** | `test_fastsim_and_fixture.inc` + `tools/test_fixture_client.py` | 同上，且须显式开启 `HOI4_AGENT_TEST_FIXTURE_CONSOLE=1`；不进入 `action_protocol.h`（仍严格 `1..151`）且不暴露给 `mcp_server.py` | **0 影响**（套件二强制 `fixture_console=False` 并做锁定断言） |
| **无渲染降载开关** | `g_norender=1` / `g_nogui=1` / `g_debug_smooth=0` | 仅限 `\test\reports\` 隔离主机 + `HOI4_AGENT_TEST_NORENDER=1`；跳过地图/UI 绘制但保留完整 Clausewitz AI 与内存状态 | **0 影响** |

- **实测极速推演性能（Ryzen 9 9955HX，1936 GER 180 天完整 AI 推演）**：
  - 原版 5 速基线：`150.42s`（`1.20 天/秒`）；
  - 纯逻辑极速泵（`0x1f3670` `QueueTick` + `0x22c9c20` `ProcessCommands` 每帧 `<=350ms` 切片，零超调、全事件/和会/告警实时中断）：**`76.34s`（`2.36 天/秒`，实测 5 速的 `1.97×`）**；
  - 支持双隔离实例并行（各占独立隐藏桌面与 PID 级共享内存），吞吐可继续横向叠加。

---

## 2. 套件一：作弊式全功能摸底测试

```powershell
# 需先编译 build/Release/version.dll 与 hoi4mcpagent.dll（python tools/verify_all.py --build）
python tools/capability_audit.py --out-dir test/reports/capability_audit_latest
```

### 运行机制
- 依次启动 3 个完全隔离的测试舞台：`1936 GER`（科研/建筑/产线/设计器/军工/训练/编组/战线/海空/外交/存档回环/计算器/战术宏/边界拒收）、`1936 ITA`（开局实战进攻/合法宣战/埃塞俄比亚真实和会/占领法案与释放国家）、`1936 ENG`（附庸自治度/召唤盟友/间谍大师 fail-closed 探测）。
- 自动读取 `equipment.designer_observe` 的实时 `dlc_bits`，如实区分 5 种状态，绝不伪造通过：
  - `PASS`：在真实 `hoi4.exe`（`1.20.2.0` / `1.20.1.0`）上执行并返回合法回执；
  - `DLC_NOT_ACTIVE`：当前纯 Steam 隔离主机未加载对应 DLC（例如未启用 La Resistance `0x20` 或 Arms Against Tyranny `0x400`），且已实机验证桥接正确返回 `CONTEXT_UNAVAILABLE`（fail-closed）；
  - `BLOCKED_BY_SCENARIO`：代码路径可用，但短窗内未构出特定前置条件（例如缺旧库存转产或特定伞兵编制）；
  - `FAIL`：暴露出的真实缺陷。

### 实机摸底基线（`1.20.2.0`，Steam 隔离主机 `dlc_bits=0x1f`）
- **150 项命名操作码**：`PASS=123`（活跃 DLC 134 项中通过 **91.8%**）| `DLC_NOT_ACTIVE=16`（16/16 fail-closed 核验）| `BLOCKED_BY_SCENARIO=11` | **`FAIL=0`**；
- **25 项纯运行时计算器 + `all_summary`**：`26/26 PASS`；
- **9 项确定性战术宏（`dry_run=True`）**：`9/9 PASS`；
- **核心子系统与非法边界探测**：`state_digest` / `theater_map`（18 行 ASCII 地图）全部 `PASS`，4/4 越界请求（`count=65`、`series=100`、非法操作、过期 revision）全部按预期拒收。
- **实机抓出并修复的原生 C++ 缺陷**：
  1. `navy.refit_ship`（opcode 138）：补齐 `CShip + 0x60/0x6c` 同型船体预校验与专用 `NativeAdapter_NavyRefitShipCheck()`，消除跨船体静默忽略及暂停态拆队改型 119 秒超时；
  2. `military.leader_recruit`（opcode 89）：修复 `CCreateUnitLeaderCommand` 叶构造函数因无 `.pdata` 被 `ArmyOrgCode` 误判导致静默不可用的缺陷；
  3. **`1.20.2.0` 适配验证**：全量重映射 1,105 个原生 RVA（`rva_map_1202.h`），补齐 `EEquipmentStat::max_strength_factor` 插入导致的 `+8B` 装备/编制/船体偏移（`EQ_OFF()` + `CDivisionDesignerModel` `0x910` 分配尺寸 + 79 项设计器属性表），并修复 `pause_in_hours` 寄存器分配（`8b d6`）与 `combat_context` 调用偏移（`0xbf8/0xc11`）。

---

## 3. 套件二：零作弊排列组合暴力测试

```powershell
# 默认跑 1936 GER (90 天) + 1936 ITA 战时 (60 天)，严格零作弊
python tools/brute_force_test.py --out-dir test/reports/brute_force_latest --ger-days 90 --ita-days 60

# 预留大型 MOD 自动化测试入口（可重复传多个 --mod）：
python tools/brute_force_test.py --mod mod/my_large_mod.mod --ger-days 180 --ita-days 90
```

### 四层 Oracle 断言体系
1. **L1 读后写一致性（RAW Fidelity）**：校验 `research.replace`、`construction.queue`/`cancel`、`trade.modify`、`military.train`（Layer 2 单列 `3x2` 并行×串联）与 `cancel_training`、`campaign.save`/`load` 精确回档复原、`ITA` 开局真实 `military.attack`。
2. **L2 守恒不变量（Conservation）**：全程校验 `0 <= available_civ <= total_civ`、`0 <= available_mil <= total_mil`、政治点有界且非 NaN、人力非负、正向推进时间严格单调递增。
3. **L3 物理上界与防捷径证明（Physical Upper Bounds）**：
   - 验证测试控制台侧通道已被硬锁死（`FIXTURE_CONSOLE_NOT_ENABLED_FOR_THIS_HOST`）；
   - 验证无宣战理由强宣与非法训练参数被 0 副作用拒收；
   - 验证 1936 年内绝不可能出现异常灭亡主要大国（`FRA`/`POL`/`SOV`/`ENG`/`USA`）、政治点暴涨或工厂数违背产能物理上界的作弊捷径。
4. **L4 正常游玩等价性（Realism Envelope）**：核对 90 天内自然国策完成数、事件/弹窗处理闭环、工业自然增长以及战时 `all_summary` / `theater_map` / `state_digest` 全链路健康度。

### 实机验收基线（`1.20.2.0` Vanilla）
- **总结论**：**`PASS`**（总墙钟 `1m54s`，0 崩溃、0 异常）；
- **零作弊点亮独立原生操作码**：`53` 项；
- **跨系统排列组合链路**：`77/77 PASS`（`0 FAIL`）；
- **四层 Oracle 断言**：`43/43 PASS`（`0 FAIL`）；
- **双场景真实推演数据**：
  - `1936 GER`（90 天，`1936-01-01 -> 1936-04-01`）：纯模拟耗时 `29.41s`（**`3.06 天/秒`**），完成 `+2` 项国策，工厂 `63 -> 66`，`PP 2.3 -> 97.9`，处理 4 个真实事件/弹窗；
  - `1936 ITA` 战时（60 天，`1936-01-01 -> 1936-03-02`）：纯模拟耗时 `18.97s`（**`3.16 天/秒`**），开局发起真实边境进攻，工厂 `41 -> 41`，`PP 2.2 -> 71.0`，处理 3 个真实事件/弹窗。

---

## 4. 极速版本迁移与一键并行流水线（5 分钟适配）

针对后续 HOI4 补丁（如 `1.20.3` / `1.20.4`），仓库提供**零第三方依赖**的数据驱动版本配置与端到端并行流水线：

```powershell
# 1. 一键对比旧/新 hoi4.exe，~12s 生成 bindings/<sha>.{symbols,registry,vprofile} 并跑完 44/44 离线字节见证预检
python tools/adapt_game_version.py --old-exe <old/hoi4.exe> --new-exe <new/hoi4.exe> --version 1.20.3.0 --write

# 2. ~1s 离线预检已适配的 hoi4.exe（44/44 字节见证 + 指纹校验）
python tools/adapt_game_version.py --verify-exe <hoi4.exe>

# 3. 端到端一键流水线：冷态适配 + 3 路并行实机双套件（5s 启动 Fail-Fast）+ 离线全量门禁
python tools/fast_adapt_pipeline.py --old-exe <old/hoi4.exe> --new-exe <new/hoi4.exe> --version 1.20.3.0 --write --workers 3
```

- **实测端到端成绩（`1.20.1.0 -> 1.20.2.0` 冷跑全链路，0 行 C++ 修改、0 次编译）**：
  - 阶段 1（冷态 PE 匹配 1,105/1,105 精确一致 + 44/44 离线见证预检 + `.vprofile` 生成）：**`13.87s`**；
  - 阶段 2（3 路并行实机跑满 Suite 1 150 操作码 + Suite 2 零作弊 90d/60d 暴力测试）：**`4m03s`**（Suite 1 `PASS=123 / FAIL=0`、Suite 2 `PASS 77/77 & 43/43`）；
  - 阶段 3（离线门禁 `verify_all.py`）：**`~28s`**；
  - **全链路总墙钟：`4m45s`（对比改造前手工适配 ~65 分钟提速 >13×）**；小热修通过 `bindings/<sha>.vprofile` 可直接免重编 DLL 生效，仍按映像 SHA-256 与字节见证严格 fail-closed。

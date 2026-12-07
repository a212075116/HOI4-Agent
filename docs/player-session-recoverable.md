# 带有限本地纠错的玩家会话入口

## 用途

`tools/player_session_recoverable.py` 复用现有 `PlayerSession`、原生行动与 JSON-lines 协议；它不加载测试目录中的候选副本，不包含模型策略，也不启动或关闭游戏。模型仍必须由用户指定的 GPT-6.1 Sol 提供结构化决策。

先启动经过隔离的单人测试游戏，再从本仓库运行：

```powershell
python .\tools\player_session_recoverable.py --host HOST --pid PID --output FRESH_DIR --emit reference
```

将 `HOST`、`PID`、`FRESH_DIR` 替换为当前隔离宿主、真实进程和不存在的新输出目录。所有其他参数、世界绑定、时间推进和安全暂停沿用 `tools/player_session.py`；不得拿本示例替代当前状态。

## 本地拒绝与后续决策

目前仅对两个明确情形进行本地纠错：

1. 当前本国师的 `cancel.available=true` 且 `cancel.legal=false`，模型提交该师的 `military.cancel`。
2. 模型输入的行动版本不等于当前观察版本，但世界一致、行动属于入口明确列出的无单位操作、输入不含 `unit`，且用当前版本仅做校验时其余本地校验通过。用于校验的副本不会被发送或自动重试。

控制器先重新核对进程、世界、暂停和行动版本，然后在不发送原生命令的情况下记录 `locally_rejected`；该次模型尝试计入原有行动预算。

下一条 `observation` 的 `turn` 递增，并带有 `previous_rejection.reason`，分别为 `CANCEL_NOT_CURRENTLY_LEGAL` 或 `DECISION_REVISION_MISMATCH`。模型需要重新读取状态并决定另一项行动；控制器不会替模型重发。如果这次拒绝耗尽行动预算，最终 `stopped` 事件也携带该原因。

决策原文和本地拒绝保存在会话记录中；相应回合不应产生 `native-request` 或 `receipt`。其他非法输入仍按原协议停止；原生失败、过期版本、世界变化和超时不自动重试。`cancel.available` 不可用时不伪造资格；含 `unit` 行动的版本不符、不同世界和真实观察过期仍沿用原保护，不声称所有非法行动均可恢复。

## 验证范围

离线测试覆盖本地拒绝、随后合法时间行动、行动预算、原生拒绝不重试、状态过期、世界改变、外部解除暂停和畸形输入。真实游戏验收应以同一进程的原始决策、回执和前后观察为准；不把测试脚本或拒绝回执当作完整自主游玩。

## 2026-11-02 实机补充

GPT-6.1 Sol 使用本仓库 `tools` 下的新入口和原始基础模块，在同一私有德国战局与同一控制器中，先后提交已知不合法的取消及错误版本的无单位时间等待；两次均本地拒绝、各计一次行动预算，原生请求数量仍为零。模型随后从新观察独立选择自然推进 6 小时，唯一原生请求成功，游戏按目标暂停。

实机范围只覆盖上述两种具体输入，不把它扩展为所有错误都可恢复；槽 127 是测试前的私有恢复点，最后 6 小时没有另存。独立核对：`test/reports/20261102_recoverable_entrypoint_transaction/live-and-play-independent.json`；原始模型决策与回执：`test/reports/20261102_sol_player_119/recoverable_entry_live/`。

# 本国部队行动与移动时机

## 已实现

`military.observe` 的本国师增加 `action`、`movement`，合法邻接候选增加当前条件下的单段估计。
这里只读本国部队与公开地图关系，不增加敌军全知观察，不把路径存在当作已经到达。

- `action.code` / `action.label`：使用原版行动分类 getter 0xbfed80，与原版 UI 的分类映射对应。
- 分类包括 standing、defending、support、move、attack、strategic、naval_transfer、invasion、naval_transfer_intercepted、retreat、strategic_disabled、support_bombardment；未知值不猜。
- `movement.progress_raw`、`required_raw`、`nominal_rate_raw`：保留原生64位定点值，JSON 使用十进制字符串，避免浮点精度损失。
- `next_province`：当前路径第一段的目标，不是任意多段路径的最终目的地。
- `nominal_segment_hours`：当前条件下 ceil(max(required-progress, 0) / rate)。rate=0 返回 null 和 ZERO_NATIVE_RATE。
- 不可用时 `available=false`，不编造进度、速度或到达时间。

阈值来自原版 bfd140，速率来自 CArmy vslot27 的 c82620→c7f140，当前进度来自原生 movement state。
不是把直线距离换算为速度，也没有修改部队位置、组织度或日期。
`rate_scope=native_hourly_update_current_conditions`，不擅自命名为 km/h；全路线 ETA 未实现。
邻接候选的估计是该直接边在当前条件下的预测，不保证原版最终采用同一路径。

## 已观察到的稳定条件与反例

证据目录：`test/reports/20261026_tactical/`。

1. ETH 本国师717，12757→13253，单段阈值770000、每自然小时增加15000，名义总耗时52小时。
2. 两小时开发校准后，当前模型分两次控制器会话决策24、24、2小时，剩余估计50→26→2→到达。
   这不是一次不中断的52小时模型会话。首个宿主在1200秒墙钟期限正常退出，最终独立读取未赶上，失败记录保留。
3. 新独立进程按已选动作固定重放1、1、24、24、1、1小时，每步独立读取进度/原生几何阈值及所属省份，最终到达、path=0、standing。
   固定重放是回归验证，不是另一个模型策略；成功状态保存到私有 Bridge_5。
4. 最终构建反向移动时自然出现战斗：行动 move→defending，速率15000→5000，名义52小时改为153小时。
   先前的“速率始终不变”测试断言失败被保留，不能据此声称 ETA 保证成立。
5. 模型随后取消旧移动计划，等待原版四小时战斗撤退时限。独立读取确认 path=0、仍在战斗、防守分类且 retreat_allowed=true。
   这不是“取消路径就结束战斗”；私有结果保存到 Bridge_6。

## 时间回执后的观察

最初实测发现：日期回执已到目标小时，但同一帧内的部队进度尚未更新，下一帧才出现相应变化。
客户端因此只读等待 `published_ms > receipt.done_ms` 的同一会话/世界、相同目标日期且暂停的后续发布。
这个等待不是全引擎异步任务的原子屏障，不声称所有领域跨线程同时提交。
超时或换世界会保留原回执并明确禁止盲重发；等待本身不再提交行动。
五档精确停时的后续修正见[时间操作](time-actions.md)。

## 复测与边界

- `run_tactical_replay.py`：原生分类与JSON值的合成夹具，14项检查和3种JSON情形，不调用真实游戏代码。
- `verify_tactical_progress.py`：已记录动作的实机固定重放，不能覆盖现有 Bridge_5；需要新私有存档槽或独立 userdir。
- 宿主 `--owner-seconds 0` 仅在显式 stop.request 或游戏自行退出时结束；默认1200秒只是有界自测，不是游戏崩溃。
- 战斗、天气、地形修正等条件变化可能改变速率，应重新观察并决策，不预先保证到达。
- 补给、完整全军指挥、空海军、外交等仍未完整实现；当前结果不代表完整自主玩家验收。

## 跨进程恢复限制

2026-10-27私有槽36恢复时，31个师的完整行与保存前相等，但部分候选移动边的名义速率/耗时和training.queue_manpower_limit发生变化。原因尚未归因；这些派生字段不能当作读档稳定保证，使用当前查询及原版行动合法性检查。差异见test/reports/20261027_military_batch/cold-differences.json。

后续新旧实现四检查点对照已排除本轮批处理引起该组差异；人力上限确认是原版当前资格门使用的字段，移动差异的底层来源仍未定位。详见[读档后的军事派生状态](reload-derived-context.md)。

# 国策与综合非视觉回合

## 范围

当前国家初始单人战局，已批准游戏构建。未知构建、不可用世界或控制上下文拒绝操作。
新增 `focus.observe` 与 `focus.select`；没有自动完成、放弃或替换当前国策接口。
选择经原版 CSetNationalFocusCommand 校验与原生队列执行；完成回执只表示已经选中，不表示国策完成。
定义来自当前国家国策树，ID是本会话原生定义索引，不能跨战局缓存。
候选最多128项，经原版校验；即使候选仍列出，已有当前国策时本插件仍禁止再次选择。
`progress_raw` 是引擎持久化原始进度，不是百分比。
普通国策的储备、启动费用、每日进度与所需时长已新增实机观察，见[国策成本](focus-costs.md)；历史综合回合不代表完整效果解释。

## 模型交接

`tools/episode.py observe --host HOST --pid PID --output STATE` 获取科研、建设、生产、国策、军事五个领域状态与最新快照。
`tools/episode.py apply --host HOST --pid PID --state STATE --decision DECISION --output RESULT` 执行单个模型决策并再观察。
输出必须是新文件；读取要求暂停，前后会话、世界与行动版本一致，否则拒绝拼接观察。
决策字段仅允许 operation、parameter、secondary、world、action_revision、reason；military.redeploy额外允许unit原生ID。
操作仅限既有类型化语义动作，不接受控制台、函数地址、代码或视觉输入。
每次时间推进上限24小时；这不是累计回合预算，也不是可替换模型服务或无人值守策略循环。
国家控制权限和原生合法性仍由服务端验证；过期行动不会自动重发。

## 2026-10-25 实机证据

隔离host自动开局CHI，最终DLL PID54520；当前模型根据结构化状态提交七步决策：
1. 选择 CHI_unified_industrial_planning（2143）。
2. 第一科研槽选择 basic_machine_tools（337）。
3. 第二科研槽选择 construction1（370）。
4. 地点595排入一座民用工厂（类型由查询给出20013）。
5. 根据本国拥有设计创建 artillery_equipment_1 生产线。
6. 将该线分配为2座军用工厂。
7. 自然推进24小时并暂停：raw60759371 →60759395。

七次回执均 completed/OK；独立只读参考逐项核对最终原生字段：
- 国策保持选中；进度100000 →200000。
- 两科研槽进度均220000。
- 民用建设工作量3570000，独立参考分配6座工厂。
- 火炮线请求/实际工厂均2，工作量76950，单件成本350000；不是已交付库存数量。
- 日期1936-01-02，游戏小时12，最终暂停，世界incarnation1。

已有国策时再次选择及无效索引均被拒绝 CONTEXT_UNAVAILABLE，回执前后日期相同。
正常关闭游戏退出0，退出后PROCESS_UNAVAILABLE；不强杀、不改正式存档和原项目部署。
证据位于本仓库 test/reports/20261025_focus：state-0、decision-1..7、step-1..7、combined-reference.json、refusals.json、live-factory/live.json。

## 调试与限制

初版工厂定位只匹配LEA RAX，导致本国策工厂使用RDX时被关闭；错误记录保留。
共用工厂定位已支持其他目标寄存器，最终映射夹具42检查与实机七步均通过；没有跳过构建验证。
查询候选调用临时原生命令并按原生所有权释放，成功入队后对象交给原队列。
本轮不包含国策完成/后续国策解锁、跨读档控制恢复、外交、部队或战争行动验收。
完整自主正常游玩目标仍未完成；不能把综合经济演示称为完整玩家。

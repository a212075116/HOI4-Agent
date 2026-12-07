# 空域分配与制空、拦截任务

## 已打通的正常决策链

观察本国联队支持的任务 → 查询该联队的公开空域和原版分配资格 → 模型选择空域 → 原版分配 → 原版启停任务 → 自然模拟 → 独立核对与保存。
仅本国联队，不读取敌方隐藏部署、兵力或空战情报；不使用视觉、键鼠、作弊命令或直接状态写入。

## 接口

所有方法从 `military.observe.air` 的版本化方法目录发现；共享 v3 位图不再增加新位。
同一套完整联队 ID，72 字节 v2 请求，不截断为陆军 ID；单人、暂停、世界、版本和期限仍须有效。

| 方法 | parameter | secondary | 结果 |
|---|---:|---:|---|
| air.region_options | 0 | 0 | 当前联队的完整公开空域及原版资格，opcode 40 |
| air.assign_region | 0 | 空域 ID；0 为解除分配 | 原版区域选择命令，opcode 37 |
| air.mission_enable | 0 | 1 制空、4 拦截 | 原版启用该任务，opcode 38 |
| air.mission_disable | 0 | 1 制空、4 拦截 | 原版关闭该任务，opcode 39 |

均使用 `unit` 字段传完整联队 ID。示例 ID/世界/版本必须取当前观察。
`PlayerSession` 可把 region_options 作为一次零游戏小时步骤；结果进入下一观察的 `air_region_options`。
区域选择必须来自同一联队、同一会话/世界/action_revision 的选项结果。其他动作之后缓存丢弃，改选区域要重新查询。
旧 DLL 无方法、目录版本未知、选项缺失/不完整或上下文变化均拒绝，不悄悄刷新旧决策令牌。

## 观察含义

- wings[].supported_mission_mask：原版联队支持的任务位，而非按外观猜机型；任务枚举原生字符串函数确认 1=superiority、4=interception。
- assigned_region：当前原版战略空域 ID；0 未分配。
- air_superiority/interception：enabled、can_enable、can_disable；结合本接口范围与原版 Check。
- region_options.regions：ID、原版当前名称、是否包含基地所在州、can_assign。
- 空域名称与州归属来自公开地图对象；不把自定义地图用原版文件名覆盖。
- can_assign=false 只表示原版命令检查拒绝，不擅自断言唯一原因是航程。
- numeric_range_available=false：没有标称公里数或覆盖率预测；模型依据原版资格与地图关系选址，不把可分配当成作战效率或胜利。

当前实际目录 304 个空域；本次联队只有 5 个通过分配检查。
资格会随联队状态变化，执行前再次检查。当前任务启停保守限有基地/飞机、已分配区域、未训练的本国联队；不代表所有原版极端状态均支持。
原版可能处理互斥任务，完成后读取实际任务位，不伪造客户端预期。

## 原生路径与所有权

`CStratAirEnableMissionCommand` 的名称容易误导：构造器 0x19413d0 的 +0x58 是空域，不是任务位。
Check 0x19488c0、执行 0x1946880，最终调用原版区域设置；不复制其他联队的任务。
`CStratAirSetMissionCommand` 构造器 0x1941570 则接任务位与开关，经 Check 0x1948b30 和正常客户端队列。
只修改自有新命令对象，校验单一联队 CRef、参数和复制列表；转交正常队列后不重复析构。
回执完成要求实际空域/任务位符合请求，不以排队当作完成。
未知构建、对象类型/索引/来源不符关闭能力。未改 MinHook 或原插件部署。

## 实机证据与限制

`test/reports/20261027_air_missions/`：
- baseline-military.json / baseline-action.txt：旧 DLL 仅训练，新方法被拒绝。
- restore43.json：预先说明后恢复 1936.7.16，18 时；不计作模拟推进。
- options.json / independent-regions.json：304 个空域名称、基地州归属全部一致。
- player/：父模型基于原版资格选择 Western Germany（7），启用制空，自然运行 1 小时，正常关闭，再启用拦截并运行 1 小时，保存新槽 44。
- before / phase1..7 的 state/reference：所有阶段 15 个联队独立字段核对。
- guard.json：不允许的空域 1 被原生拒绝，日期与全部联队字段不变。
- replay2/result.json、python-tests.json、observation/result.json：实际资格/协议与客户端回归，不冒充战争验收。

终点为 1936.7.16，20 时，联队仍在空域 7 拦截待命。当前和平，没有空战结果，任务位开启不等于飞机出击或击落敌机。
未覆盖：实际战争/敌机出现后的出击与战果、精确航程/覆盖率、基地拥挤与油耗、联队名称/装备角色详情、转场/轰炸/重组、真实多人、槽 44 冷恢复与完整生命周期。
GUI 连续刷新仍未由本轮证明；完整非视觉玩家目标尚未完成。

# 本国军队的将领观察与指派

## 当前能力

2026-10-27：已实机通过本国军队的候选查询、原版指派、已有指挥官替换、撤下和保存恢复。
候选范围是原版本国将领池中通过当前目标原版Check的条目，**不把它扩大解释为与全部GUI可见性/灰显筛选逐项一致**。
客户端明确ui_exact_parity_verified=false、cooldown_observation_available=false；特质及完整动态修正未解析。
本次只选择独立读取为未任命、cooldown_reason_token=0且通过原版Check的Heinrici；未绕过检查或强制角色解锁。

## 观察—选择

先用military.army_leader_options，parameter为当前military.armies.targets.index，secondary=0；不接收unit。
返回army_index/id、current_leader_ref/current_leader、can_remove及带当前序号的candidates。
每名将领提供完整原生ID、引擎名称、rank_code、assigned_army_ref及原生保存字段attack_skill/defense_skill/planning_skill/logistics_skill。
原生类型码不等于整体技能等级，四个属性不等于完整战斗加成；traits_available/full_modifier_prediction_available=false。
查询后返回的context绑定当前session/world/action_revision。候选序号不是永久身份，状态变化后必须重新查询。

```json
{"operation":"military.army_leader_options","parameter":1,"secondary":0,"world":2,"action_revision":22,"reason":"先查看本军队的原生可指派候选"}
```

再用military.army_leader_assign：parameter仍为同一军队序号，secondary为本次候选序号；secondary=0仅在can_remove=true时撤下。
世界/版本/序号必须来自实际观察，不能照抄例值，也不能给另一个军队套用这份名单。

```json
{"operation":"military.army_leader_assign","parameter":1,"secondary":25,"world":2,"action_revision":22,"reason":"根据返回属性选择闲置将领"}
```

原64字节v1协议布局不变，opcode52查询、53指派/撤下；hours承载军队序号、reserved承载候选序号，不是时间推进。
旧DLL目录没有相应方法时不发送；失效名单、未知候选和师目标v2包均拒绝，不降级猜地址。

## 边界与原版路径

- 目标是当前本国、平坦且未训练/无订单的普通军队；不实现元帅集团军。
- 本国将领池来自CCountry→CCountryCharacters+0x70，原版获取调用见证为0x6ec010→0x72dc10。另一个同类型辅助列表曾17项、重启后0，未作为名单依据。
- 每项先调用当前目标的原版指派Check，之后才输出名称/属性；当前已经指挥本军队的人物可单独观察，不列为重复候选。
- 来源非空时还必须是本国普通军队，拒绝外国或不支持的上级编组引用；这不代表已验收所有跨军队调任场景。
- CSetArmyLeaderCommand RTTI0x2a0c3f8，工厂0x1840f30、构造0x183bb90、Check0x184efb0、执行0x184b2e0。
- 构造后核对+0x28将领引用、+0x30军队引用、+0x38 mode=false，失败释放自有命令，成功交既有客户端队列。未开放该附加模式，不猜测其全部语义。
- 完成要求军队真实leader_ref符合完整ID；军队及将领归属/基础属性参与版本签名。没有直接写leader/group/skill/资源字段。
- 角色字段布局及来源基于批准构建；未知版本关闭。c1e440是26字节叶函数，按实际字节校验，不能把缺少unwind误当不可用。
- 费用、调任时间和其他副作用走原版；目前没有完整费用/冷却预测，模型不得把未提供字段当作零。

## Evidence → Finding → Path

| Evidence | Finding | Path |
|---|---|---|
| options-state.json与原查询回执 | 36项本国池/目标原版Check候选，四项键由原版token表识别 | 父模型先看数据，再做选择，不预置历史名字 |
| assigned-reference.json | 选择Heinrici（防御5/规划4/后勤3），军队245→将领161、将领161→军队245 | 原版指派确实生效，不是入队或UI文本冒充 |
| guards.json | 已改变版本的旧名单、未知候选、错误师目标包拒绝且独立数据不变 | 名单不能随状态变化盲重用 |
| removed-reference.json及final-removed-reference.json | 原版撤下后双方引用为零 | 明确支持撤下，而不是直接清字段 |
| final-replaced-reference.json | 最终DLL替换为Kluge，旧Heinrici反向引用清除 | 已有指挥官替换不是只支持空军队 |
| save61-hash.json、final-restore61.json、final-reference.json | 主线新存61后，两轮明确恢复均保留Heinrici和三师军队，日期1936.8.8.8 | 测试替换/撤下分支不作为主线战略，读档不算自然推进 |

证据目录：test/reports/20261027_army_leaders/。
本次指派时政治点数和所观察指挥点数均未变；不能泛化为所有将领操作免费。
266项Python（新增8项）、40项实际引用/所有权/名单/来源归属夹具及21项观察回归通过。
完整GUI筛选一致性、特质/有效加成、冷却预测、父级/元帅/外派场景、战争中调任及多人仍未验收；完整非视觉玩家仍未完成。

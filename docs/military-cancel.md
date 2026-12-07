# 原版停止命令与本国战斗关联

状态：military.cancel已由当前模型在实际恢复的ETH战场中执行；原版进攻路径被清除。
不声称停止一条进攻指令就会结束所有战斗；本篇低组织度案例未证明撤出；后续[及时撤退](manual-movement.md)另有独立成功案例。

## 接口

```json
{"operation":"military.cancel","parameter":0,"secondary":0,"unit":"0000071000000033","world":2,"action_revision":15,"reason":"Stop the low-organization offensive order"}
```

使用当前观察的unit/world/revision。两个普通参数必须为0，只接受本国拥有且控制的师，不能指定目标省份或裸指针。
已批准构建、单人私有host、暂停、当前世界/版本及期限校验沿用行动协议；未知绑定关闭，不回退控制台或视觉。
回执成功需原版命令入队，且后续观察到路径清空、原版旧目标重置为当前省份；不是仅返回“已发送”。 持续会话现额外返回 `action_outcome.combat_exit_observed`；true/false只反映该次已验证战斗关联数，null表示无法判断，不把停止目标当作脱战。
回执的 `completion_scope=goal_current_no_destination_observed_not_combat_exit` 仅表明确认时目标为当前省份且没有目的地；这些条件可能在命令前已成立。2026-11-10 私有局守军2收到OK后仍有1个战斗关联，故模型状态投影为 `combat_exit_observed=false`；该投影先用真实记录重放及合成会话验证；2026-11-10 私有战局中，师09停止进攻回执OK后仍有1个战斗关联，实际持续会话状态返回 `combat_exit_observed=false`，随后通过原版移动到6512并观察到战斗关联为0。证据：test/reports/20261110_production_1194/continuation-player/。
只计一次行动、0模拟小时。闲置且无路径/无战斗关联的师拒绝；未拥有单位、额外目标等输入拒绝。

## 原生依据

CCancelMovementCommand主表0x29b1e20；原版构造0x135fdb0接受单位指针和resetGoal参数。
UI调用0x14d125b明确传true；本实现按相同语义由游戏分配0x48字节，再原生构造，不改单位路径/目标字段。
构造器自己创建单位引用向量并管理游戏分配器所有权；检查0x1368790的第二个失败原因输出参数明确传nullptr。
原版队列仍为0x2250b00；未派发失败用原版删除析构，派发后由原版队列管理。
执行0x1365c20调用原版停止逻辑，并按resetGoal把目标改回当前省份；适配层只读取结果，不写该字段。

military.observe的units[].cancel提供available、legal、combat_memberships。
关联列表来自原版可取消谓词0xbf9ed0所遍历的CArmy+0x1a8/+0x1b4；逐项核验CLandCombat或CLandBorderWarCombat。
它表示本国师的原生战斗关联数，不是胜负、对手兵力或完整战斗遥测。
legal使用原版谓词，尊重特殊移动状态及战斗时限；legal=true不保证脱离所有关联，不能解释为“敌方停止攻击”。
新状态加入MilitaryHash，资格/关联数变化会更新action_revision；不可用时明确原因，不把未知当作0。

观察位AO_MILITARY_CANCEL=262144，必须有AO_MILITARY，flags允许范围524287；v3布局仍112字节。
行动opcode19，当前v2布局72字节，unit为完整64位ID，hours/reserved均为0。旧v1只兼容早期可表示的ID；见[完整部队身份](full-unit-identity.md)。

## 实机证据 → 结论 → 下一条路径

目录：test/reports/20261025_cancel/，最终游戏PID71740，未开启诊断模式。

| 证据 | 观察 | 结论 / 限定 |
|---|---|---|
| model-cancel/state-0001.json | 正常加载上轮Bridge_2，ETH44/raw60759467，师710路径13250、组织8.141%、战斗关联2 | 复用真实战场，没有重新搭造或强判状态 |
| receipt-0002/state-0002.json | cancel completed/OK，仍暂停、日期不变，路径变0，关联2→1 | 进攻指令已停止，不是所有战斗结束 |
| state-0003.json | 模型随后选择原版合法友方移动至2072 | 接口接受，但不能据此宣布撤出 |
| state-0004/final-reference.json | 一天后仍在13238，路径2072，关联1，组织2.818% | 真正撤出尚未证明，需要继续核实撤退语义 |
| final-reference.json | 本国13师身份/位置/组织强度比、原版取消资格和关联计数均独立读取匹配；剩余对象为CLandCombat | 不调用游戏谓词的参考实现 |
| verification-live.json | 无任务闲置师、缺失单位拒绝CONTEXT_UNAVAILABLE；带目标取消请求BAD_REQUEST | 原生请求输入门已实测 |
| cancel-fixture/result.json | 实际请求源码9项合成检查，包括多人拒绝、派发及状态确认 | 多人实机未验收 |

同一个模型会话4次决策：载入→停止→友方移动→自然24小时，均OK；加载后明确world1→2重绑定，最终暂停。
游戏正常关闭exit=0；原项目、正式部署、原Bridge_2哈希未改变。
原生强度比例的最大值缓存会变化：取消前后的比例上升不能直接解读为补员；参考记录保留当前量/最大量，未宣称即时治疗。

## 未完成的撤退分支与保存场景

普通移动能产生路径并曾实际到达，但在这次受攻击场景下还不能把它当作“立即撤退”。
反汇编显示CUnitMoveAction+0x5c控制是否写入原生最终目标；默认工厂为0，可能与UI手动移动/撤退参数不同。
这是下一条调查线索，不是已确认原因；应追踪参数化构造器0x1360730/0x1233dd0的真实UI调用，不能猜位或直接写单位字段。

私有Bridge_3保存了停止后的剩余关联及友方路径：
test/reports/20261025_campaign_load/userdata/save games/Bridge_3.hoi4，SHA256 98657e0175533e51aa4b671f1e70da9dbd5a62d2696238ec2562d9ea73d65805。
原Bridge_2仍完整，可复现实机停止前条件；优先用暂停存档检查，不让低组织部队继续盲目作战。
完整战斗角色/胜负、撤退控制、补给与广泛外交仍未完成。

后续已修正手动构造/目标/路径准备并新增原版combat_retreat_allowed，详见[手动移动](manual-movement.md)。不要把本篇早期失败案例改写为成功。

# 本国师战备比例与当前国家参战状态

状态：批准构建下，CHI 57个师与ETH 13个师均完成非视觉实机独立核对。
当前模型实际使用新状态下达合法战略转移，观察组织度代价，再选择原地休整；不是仅输出几个未验证字段。
本篇仅验收战备观察；后续[普通移动/敌对省份指令](ordinary-military-orders.md)另有实机证据，完整战备、补给或敌军情报仍未实现。

## 结构化字段

military.observe保持military_context_version=2，新增可选字段：

- units[].readiness.available；为true时有strength_ratio_raw、organization_ratio_raw。
- readiness_ratio_scale=100000；100000表示100%，21830表示21.83%，整数避免浮点误差。
- 绑定/读取不可用时available=false、reason=NATIVE_READINESS_UNAVAILABLE；不是把未知值填0。
- strength是原版unit_strength所用的兵力/强度条比例，不是人数，也不宣称单独反映装备充足率。
- supply明确available=false、SUPPLY_FIELDS_UNVERIFIED。
- war_context.available、at_war来自当前国家的原版has_war谓词；不是由外国邻省推断战争。
- opponents_available与attack_orders_available仍false；参战不代表与每个外国邻居敌对。

只读本国拥有且控制的师，不读取敌军隐藏状态。行动以当前快照能力门为准；后续普通移动/攻击也必须通过具体关系与原版检查。
新比例及战争状态纳入MilitaryHash，变化会更新action_revision，旧观察不能继续下令。
未验证新绑定时保留原有身份/位置观察能力，但明确新字段不可用。

## 原生依据与边界

CHasUnitStrengthTrigger槽23函数0x45bef0，经虚表+0x110调用单位比例getter。
CHasUnitOrganizationTrigger槽23函数0x45be00，经虚表+0x138调用单位比例getter。
CArmy主表0x295a2b0对应槽34=0xc87920、槽39=0xc82b60；函数只写调用者的输出值，不修改部队。
两者读取原版当前值和最大值，乘100000再整除，按原版规则夹到0..100000。
依赖的槽31/33/36/38和getter加载代码、触发器类型与调用见证全部核对；只在批准SHA下启用。
校验每次军事读取只做一次，不能放入每个师/每条候选命令循环重新扫描绑定。

独立参考不调用游戏getter：读取当前量+0x420/+0x428，缓存+0x138中的最大量+0x288/+0x280，重算比例。
发现保存解析器lea +0x410/+0x418指向可序列化字段包装区，直接当数值会读到地址；此候选在开发诊断中被排除，未暴露给模型。

CHasWarTrigger槽22函数0x3d9b90，取当前国家+0xf88的CDiplomacyStatus，再调用0xd3fd60(status,0)。
唯一RTTI、代码及列表边界核对后才调用；独立参考按同一已反汇编谓词读取计数/关系类型，不调用原生函数。
CHI和平阴性、ETH参战阳性均实测；不据此声称对手名单、战争外交操作或参战双方完整关系已实现。

## 实机证据 → 结论 → 下一步

目录：test/reports/20261025_readiness/。

| 证据 | 观察 | 限定结论 |
|---|---|---|
| initial-query/reference.json | CHI 57个师所有比例、身份/位置逐项一致，at_war=false | 本国状态与和平谓词已核对 |
| model-readiness/、after-order-reference.json | 当前模型依据满兵力/满组织及和平状态，把000006a400000033由9843正常战略转移到6904 | 原版合法命令、真实路径；不是瞬移 |
| after-day-reference.json | 一天后实际到达；兵力100%，组织21.83%，由1309800/6000000独立重算 | 到达不等于恢复战备 |
| final-reference.json | 模型据低组织选择休整而非再次移动；再一天组织33.67%，兵力100%、位置6904 | 新状态实际改变了后续决策 |
| eth-query/reference.json | -start_tag=ETH，国家44、本国13师均匹配，at_war=true | 参战阳性验证，不是模型战争行动验收 |
| readiness-fixture/result.json | 实际MilitaryHash源码8项合成检查，比例/可用性/战争变化更新版本，未知绑定拒绝 | 不替代getter真实ABI，ABI由实机支持 |

CHI模型共3次决策、累计48小时，均completed/OK，最后暂停。CHI/ETH测试均正常退出0。
早期发现指针型候选字段后先核实原版触发器getter，未直接暴露猜测字段；原始诊断保留。
测试启动器新增--tag，只允许三位大写原版标签格式；无效带参数文本拒绝。游戏不接收自由启动命令。

## 下一步

[普通移动/敌对省份指令](ordinary-military-orders.md)已单独验收；[停止及本国战斗关联](military-cancel.md)已接入，真正撤出和完整战斗状态仍须补齐。
结合已验证参战状态，逐项绑定实际对手和玩家可见目标上下文；不得把“at_war=true”当任意攻击授权。
补给、人数/装备缺装、战斗细节仍明确不可用，不用比例字段冒充这些能力。

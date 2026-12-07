# 普通移动与敌对省份攻击指令

状态：military.move、military.attack已在真实单人ETH局经当前模型调用；普通移动已实际到达。
攻击只验收原版合法指令、实际路径与后续本国状态变化；没有宣称夺取目标、战斗胜利或完整战斗信息接口。
不使用控制台、瞬移、直接改控制国、截图、OCR、屏幕坐标或模拟键鼠。

## 语义接口与范围

- military.move：本国拥有且控制的师，目的地为本国拥有且控制的直接陆地邻省。
- military.attack：同一类本国师，目标邻省控制国必须通过原版has_war_with关系判定为实际敌对国。
- 命令需满足当前原版逐目标合法性，早期验收只覆盖 `edge_kind=0`。2026-11-10 私有战局中，类型2的6462→6512经当前原版报价允许，三个师随后均实际抵达且战斗关联为0；类型2的地理含义尚未核实，不能据此宣称所有类型2边或海运均可用。任意远程目标、盟军领土和排队多目标未开放。
- 使用完整原生unit ID及target省份ID，绑定会话、world、action_revision、截止时间；单人、暂停、批准构建及私有host。
- opcode仍为17、18，当前以v2/72字节传完整部队ID和target，不再固定任何ID后缀；兼容范围见[完整部队身份](full-unit-identity.md)。
- 成功回执表示原版队列接受且路径/到达状态已观察到，绝不表示战斗胜利或移动已经结束。
- 新观察位AO_ORDINARY_MOVE=131072，flags允许范围262143，必须同时有AO_MILITARY；布局仍为v3/112字节。
- 快照的ordinary_orders_available还要求全局行动上下文可用；查询中的同名字段表示原生命令绑定可用，不能绕过快照门。

military.observe新增ordinary_movement_options：unit、from、target、owner、controller、edge_kind、relationship_known、at_war_with_controller、legal_move、legal_attack。
最多128条，每个本国所在省份选一个代表师；complete只针对这批代表师邻接候选，不是全军所有命令或整张地图。
完整对手名单仍未提供，但候选邻省控制国的具体关系已核对；has_war=true本身从不授权任意攻击。

## 原生来源、ABI与所有权

CMoveCommand主表0x29b1bc8。初版用默认工厂0x1365020；当前已改为[原版手动参数化构造及路径预检](manual-movement.md)。
单位引用位于嵌套行动+0x10；当前由原版构造器建立目标向量，不传入插件堆缓冲。
调用检查槽9，经嵌套槽10执行原版移动合法性判断；队列用现有0x2250b00，所有权规则与其他原版命令相同。
候选探测后用原版删除析构释放；派发后交给原版队列，不重复释放。

重要ABI差异：普通移动check保留第二个失败原因输出参数；本实现明确传nullptr。
不能照搬战略转移的单参数check。首版漏传此参数，候选查询超时并观察到协议异常；正常关闭、改正ABI后同场景查询和实机行动通过。
原始失败报告live-eth与initial-query.json保留，不改成成功；最终验收仅使用live-eth-abi中的修复版。

具体敌对关系来自CHasWarWithTrigger槽22的0x3d9c40：通过GameState标签索引取得CDiplomacyStatus中的CRelationStatus，读取其+0x2e8战况关联及+0x49有效标志。
代码、RTTI、索引和可读范围核对后复现这段只读判定；随后仍由原版移动check裁决，不自己强判合法。
关系变化纳入邻接signature，更新action_revision；未知关系不当作敌人。

## 实机证据 → 结论 → 下一条路径

目录：test/reports/20261025_normal_move/；-start_tag=ETH，最终PID48648。

| 证据 | 实际观察 | 限定 |
|---|---|---|
| initial-relations-reference.json | 57条公开邻接/归属和具体战争关系独立核对；控制国16敌对，2/245非敌对 | 不读敌军隐藏单位 |
| model-attack/ | 模型攻击13250，原版检查/队列通过，师0000071000000033产生真实路径 | 不是强制夺取省份 |
| after-day-reference.json、after-two-days-reference.json | 攻击师仍在13238，目标13250；强度/组织100%→93.287%/82.578%→84.736%/59.987% | 仅本国状态与目标控制观察，不等于完整战斗遥测 |
| model-attack/、model-last-day/ | 普通移动师0000070f00000033由5010最终到8036，路径清空，兵力/组织均100%；反向驻军列表也匹配 | 实际到达，不是只验收回执 |
| verification-live.json | 友方攻击、中立国攻击、将友方移动用于敌方目标均CONTEXT_UNAVAILABLE；未改变暂停状态 | 实机意图区分与关系门 |
| ordinary-fixture/result.json | 实际请求源码11项检查，模拟适配层 | 不替代原生命令ABI验收 |

同一游戏/world内3个控制会话共6次实际决策、自然运行96小时；中间一次等待模型输入超时安全暂停。
后续会话使用新预算和新观察，未重发攻击/移动指令，也没有重启游戏；不冒称一次未中断会话。
最终攻击师强度65.691%、组织8.141%，目标仍属敌方；这是需要取消/脱离能力的测试状态，不是胜利案例。
普通移动与上一轮CHI战略转移不是同单位同路径A/B实验，不能据此宣称普遍的组织度差异数值。

## 保存的后续场景

私有槽2：test/reports/20261025_campaign_load/userdata/save games/Bridge_2.hoi4。
SHA256：46e501855812bbdd8f107524411730985301b089d2b8eb00086b9102aa129266。
暂停的ETH，日期raw60759467；攻击路径仍在，普通移动已到达。文件及保存回执见preserved-scenario.json。
游戏正常退出0，正式存档及原插件部署未改变。

后续[原版停止命令](military-cancel.md)已加载此槽实测：进攻路径清除、关联2→1；该低组织度案例仍未证明撤出，后续及时撤退已单独验收，见[手动移动](manual-movement.md)。继续扩展完整战斗/耗时观察，不让低组织部队盲目作战。
补给、敌方兵力、完整作战计划、战斗结果/撤退控制仍未完整实现，能力缺口不回退视觉或作弊。

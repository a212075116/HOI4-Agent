# 本国参与战斗的原版界面上下文

新版1.19.4.2的地址、验证和限制见[新版战斗上下文](version-1194-combat-context.md)；下文旧版地址及历史实机结果不自动适用于新版。

## 观察范围

military.observe附带combat_context。仅从当前本国拥有且控制的师的战斗成员引用收集标准CLandCombat，不扫描全世界战斗或敌国军队。
不支持的边境冲突或无效关系返回available=false，不伪造空战斗或零敌军。
同一战斗由多个本国师引用时合并，own_participants仅列本国完整师ID。
id为经过原版引用解析器核对的完整战斗引用，仍受进程会话/world约束，不是地址或永久世界ID。

## 每项内容

- province与province_context：实际战斗省份及已有公开地图信息。
- terrain_name：原版战斗界面使用的地形本地化名称。
- own_side：由原版国家集合判断attacker/defender；无法唯一判断时undetermined，不硬猜。
- native_progress_text：原版COMBAT_PROGRESS说明getter，以当前玩家国家为视角，保留其格式化文本。
- progress_text_available/terrain_name_available：文本失败明确标记，不编造说明。
- enemy_participant_list_available=false、combat_width_available=false：本轮没有未经验证的敌方名单、宽度或具体兵力。
- forecast_is_guarantee=false：原版“正在获胜/预计若干天”仍是预测，不能当作真正结束时间或战果。

不把自己的组织度/兵力比例换算成虚构胜率，也不解析本地化文本强行判定真实胜利。
部队接战/组织度暂停仍只使用模型显式关注名单；观察域本身不新增全军暂停条件。

## 原版依据和安全边界

本国CArmy+1a8/count1b4战斗引用已有取消移动与战斗成员接口见证。
验证CLandCombat29a83d8、引用18经221f310解析为对象+10、两个CLandCombatant29a82c0反向关系18与攻击标志d8。
战斗地点38由原版ce7410读取；CProvince地图几何b8/地形a8由战斗UI15d3f60直接使用。
地形名称原版623700，进度文字13e1ec0，原UI15d4b31按玩家国家520/524调用；不实例化GUI、不截图、不操作输入。
原版进度分支使用COMBAT_ATTACKER_WINNING/DEFENDER_WINNING/UNDECIDED/WE_ARE_WINNING/WE_ARE_LOSING和持续天数文本。
只调用原有界面getter；返回字符串由现有NativeTextConsume用游戏分配/释放规则消费，不释放借用指针。
严格校验当前批准SHA/原代码、对象类型、成员数量/容量、反向关系、省份表和地形类型。未知版本关闭，不猜偏移。
每师战斗引用上限128，合并战斗上限256；重复单师引用拒绝。无标准战斗时返回经过验证的空列表。
签名只纳入战斗身份、省份、我方视角和本国参与师，不每帧分配进度文本。说明仅在显式JSON查询时获取。

## 证据

test/reports/20261027_combat_context保存原UI代码见证、当前本国实际战斗引用、读取边界夹具和同日期实机查询。
夹具模拟原版函数，不代替真实getter调用。原版预测、后续自然战况与保存以verification.json为准。

## 实机结果

保存91并事前说明后恢复同日期1937.8.24.1：真实战斗引用4450000003e位于Aarhus6364，我方attacker、地形Plains，仅装甲师4594在本国参与表中。
原版文字为当前正在获胜、估计还需7天；采掘科研已经空闲，第一次等待以零进度正确提示科研交接，模型选择合法1937采掘II后继续。
自然推进72小时至8.27.1：原版仍提示获胜，估计少于一天，当前本国参与增加为步兵02与装甲4594。再24小时后战斗仍未结束、仍提示少于一天，说明不能把预测当成精确计时或已胜利。
再48小时至8.30.1：两师实际进入6364、战斗成员清空，province controller由丹麦变德国、owner仍丹麦；新观察域available=true且battles=[]。这是实际控制变化，不是用文字判断胜利。
空战斗状态连续五次只读查询，日期与完整军事快照保持不变；独立本国战斗成员读取同样为空。保存主线92，没有恢复战前重打或强制结束战斗。
本轮自然推进168小时（首次24+随后72/24/48），读档不计时。南侧两师保留；四师进攻与两师防守的原计划没有被本观察模块改写。

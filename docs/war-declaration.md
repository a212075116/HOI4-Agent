# 原版资格查询与正常宣战

## 接口

先使用diplomacy.declaration_options，parameter为当前公开目标国家ID、secondary=0。
返回本国对该直接目标的实际已完成战争目标列表，index保留本国当前列表索引；不能把数组位置当作稳定ID。
然后使用diplomacy.declare_war，parameter仍为目标国家ID、secondary为刚查询且can_declare=true的目标index。

    {"operation":"diplomacy.declaration_options","parameter":25,"secondary":0,"world":2,"action_revision":22,"reason":"核对当前丹麦宣战资格"}

    {"operation":"diplomacy.declare_war","parameter":25,"secondary":1,"world":2,"action_revision":22,"reason":"使用刚查询并通过原版检查的本国已完成目标"}

示例CID/index/world/revision只能由当前观察替换；战争目标准备进度达到某个数字本身不是宣战权限。
CLI先查询：

    python tools/act.py --host HOST --pid PID diplomacy.declaration_options --target CID

随后显式选择：

    python tools/act.py --host HOST --pid PID diplomacy.declare_war --target CID --goal-index INDEX

缺少显式goal-index在观察或发送前拒绝，不自动选择首项。

## 观察与限制

politics.diplomacy.declaration声明能力；具体资格在显式查询中返回，不每帧为所有国家创建行动探针。
选项含goal_type、states、can_declare及原版native_reason。根at_war按本国与该目标的双边关系读取，不能用“正在某场战争中”替代。
没有已完成目标时列表为空；native_reason保留原版提示，不赠送目标，不把计时活动消失当作完成证据。
旧progress_observation中的declaration_eligibility_available=false仍表示其原始实例视图不含资格；真正资格使用本页独立查询，不混同两种范围。
费用预览尚不完整，cost_preview_available=false；资格/费用条件仍由原版检查执行，不猜固定费用。
当前只选择本国储存、source为当前国家、target为直接目标的实例；傀儡上级目标归并及目标过期等更广场景未验收。

## 服务端校验

- 只限单人私有host、批准构建和可控地图上下文，未知版本关闭。
- 查询绑定世界、行动版本、日期、目标以及目标实例的完整引用；任一改变需要重新查询。
- 发送前重新读取本国实际目标实例、核对归属和引用，并再次运行原版检查；不接受模型提供地址或任意目标引用。
- CDeclareWarAction默认构造后保留force0、send1、原版默认模式。只填写本国、目标、当前行动日期和选定实例引用。
- 行动对象内部的日期是原版UI参数，不是修改游戏全局日期；查询/宣战自身不推进游戏时间。
- 使用原版CDiplomaticActionCommand::Check和客户端队列，不直接调用宣战执行函数。
- 完成回执要求本国与目标双向HasWarWith条件均成立，且本国战争状态成立；单一“国家在战争中”不算成功。
- 不自动启动进攻、吞并或资源赠送；后续军队行动由模型另行决策。

## 原版依据与证据

CDeclareWarAction表298b820、默认构造10f9bd0、参数构造10f9a70；原UI12ede9b传当前日期，默认模式参数0。
本实现以默认构造建立对象后填写与UI一致的本国/目标、内部日期30/48和原始目标引用78，不改变force70等权限位。
Check1138e10、行动理由1130ec0；执行1105a00仅用于静态见证，不由桥接直接调用。
双边战争状态严格对应HasWarWithTrigger::Check3d9c40：关系2e8为CWarRelation2960288，49非零视为不活动。
不是此前猜测的关系2d0，也不是通用国家at_war。

证据目录：test/reports/20261027_declaration。旧DLL拒绝新操作；修改版在尚差30天时原版提示没有战争目标，真实宣战请求CONTEXT_UNAVAILABLE。
正向完成、原版队列与战局变化以本目录verification.json记录为准，源码夹具不冒充游戏验收。

## 实机结果

1937.7.4原始准备尚差30天时，查询选项为空，原版理由为没有战争目标；直接宣战被拒绝。该阶段日期不变，没有提前放行。
持续实际游玩至8.3.2：计时活动消失，本国生成take_state目标，州912；独立查询目标25返回index1/can_declare=true。先保存战前83，再重新查询并由当前模型选择该项。
原版命令完成后日期仍8.3.2，本国及丹麦HasWarWith双向均true；独立外部读取双方对手列表分别[25]/[1]，战争关系类型2960288且均活动。目标由原版消耗，后续列表为空。
保存84后启用既有进攻线6；只对白名单六师监测接战/组织度，实际2小时后六师均出现真实战斗成员和attack状态。接战不是胜利，战斗结果仍以后续观察为准。
战争期间未自动换用吞并、无敌、资源赠送、目标授予或控制台；游戏持续时间与守卫拒绝、保存均在verification.json记录。

后续继续24小时和72小时，至8.7.4：五步兵师进入11251，原战斗成员清空；公开邻接数据确认该省owner仍25、controller已1。这是占领控制权，不是吞并或整场战争胜利。
原版完成单省目标后自动清理辅助5/进攻6/连接7，当前只剩前线root1、覆盖11366/11251；未由桥接删除完成图，后续不得沿用已不存在的旧计划ID。
在与丹麦交战期间，对中立瑞士查询at_war=false、选项为空；重复对丹麦宣战以及缺目标的瑞士请求均被拒绝，另外零/越界/错误包版本/旧世界守卫通过且日期与战争状态不变。
主线保存85；83仅为真实战前检查点，84为宣战后进攻前检查点。没有恢复战前分支重复宣战。

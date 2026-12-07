# 指定参与师的原版进攻创建

## 为什么分成独立动作

旧military.offensive_create仍明确选择整个当前军队，保持既有语义。
新military.offensive_create_selected必须提供selected_units，才能让北侧进攻不抽走南侧防守师。
没有名单、名单文件缺失、损坏或上下文不符都拒绝，不回退为整军参与。

## 模型输入

先查询military.offensive_options，读取当前军队、根前线和候选；再提交：

    {"operation":"military.offensive_create_selected","parameter":1,"secondary":2,"selected_units":["UNIT1","UNIT2"],"world":WORLD,"action_revision":REVISION,"reason":"只选择当前北侧四师，保留南侧两师"}

UNIT必须是当前该军队members中的完整小写16位十六进制引用，名单1..4096项、非零且无重复；同时受玩家会话输入总字节预算约束。
parameter为当前军队目录index，secondary为同上下文进攻候选index。不能跨军队选择、用地址替代引用或用旧世界的候选。
selected_units只允许在此动作中出现；给旧整军动作附带名单会报错，防止误以为旧动作支持部分选择。
CLI读取UTF-8 JSON字符串数组：

    python tools/act.py --host HOST --pid PID military.offensive_create_selected --hours ARMY_INDEX --technology CHOICE_INDEX --selected-units-json PATH

## 传输与执行

新opcode66使用既有64字节v1请求。独立二进制selection文件在发送请求前以排他方式完成写入。
56字节头绑定magic/version/长度/数量、请求ID、进程instance、world、行动revision、军队index和候选index，后接64位师引用。
读取时验证精确长度、上限、非零引用与全部上下文；消费后删除文件。C++层再次验证唯一性和当前本国军队成员关系。
不存在用户提供的游戏内路径、指针、脚本或任意控制台文本。

实际构造仍为原版COrderNewFrontCommand九参数接口，改变的只是传入的选择数组。
命令构造后核对实际引用数组恰为选中集合、目标军队/父计划/单省目标及原版默认模式；随后走原版Check和队列。
旧整军调用默认选全部成员，单独回归，不静默改变。

## 完成与后续观察

回执除了确认新原版进攻图，还要求新进攻线实际assigned_units恰为选择集合。
已有每个计划中未选中师的关系在完成核对时必须保持；不能只看命令入队或显示一个箭头就报成功。
该保证是完成时的核对，不是冻结原版AI。占领、前线分裂或后续玩家动作仍可能改变分配，之后必须重新观察。
后续开启、战斗及组织度等待独立由模型决策；不会直接移动、传送或强改省份控制者。

## 证据

test/reports/20261027_selected_offensive记录旧版拒绝新opcode、固定名单/协议/构造/受保护关系夹具，以及同一真实丹麦战局的部分进攻验收。
夹具模拟原版构造与数据，不冒充实机。具体选择名单、防守关系、行军、战斗和保存以verification.json为准。

## 本轮实机结果

保存89并事先说明后重启，恢复1937.8.19.23。同日期下北侧四师、南侧两师关系先核对。
当前模型选择Aarhus6364/3VP，显式名单为北侧根11四师，南侧根1两师不选。新原版辅助15/线16/连接17创建后，线16实际恰有四师，南侧两师仍在根1；完成回执通过保护检查。
启用实际新线16，2小时后仅北侧四师接战，南侧两师站立无战斗；再自然推进72小时，南侧驻守11251的步兵仍留在该省，另一师留Kolding。北侧战斗仍在进行，未声称夺取Aarhus。
等待策略对已交战北侧关闭重复接战暂停，对南侧两师继续保留接战报警，六师均有组织度50%阈值；不是全世界部队统一暂停。
48项实际构造/保护/协议夹具与15项旧整军构造回归通过，Python357项通过。构造函数参数selected与旧本地变量重名导致的首次编译错误已修正并保留日志；最终构建0错误0警告。

实机补充：缺名单文件、错误请求/instance/world/revision/军队/候选绑定、零/超限数量、零引用、截短和尾随字节共12种原始请求均BAD_REQUEST，未新建进攻图，绝不转为整军命令。保存主线90至1937.8.23.1，Aarhus仍在作战，未验收城市夺取或完整战争胜利。

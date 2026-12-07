# 原生进攻计划创建与关系图

## 当前可用范围

`military.offensive_options`（opcode59）查询当前本国军队的目标；`military.offensive_create`（60）以查询返回的index创建普通原生进攻计划。parameter为当前军队目录index，secondary为候选index；查询secondary必须0。

当前只支持：普通、非训练、全体成员归本国的军队，已有且停止执行的前线根计划，根前线直接相邻的公开外国陆地省份，单省目标。只允许一组辅助进攻计划；已有辅助节点时返回空候选，不悄悄重复添加。不是任意手绘折线、矛头、元帅或跨军队计划。

模型先读取offensive_options，再在相同session/world/action_revision和完整军队ID下选择。原生端重新计算公开邻接、归属、父计划与候选匹配；缓存的旧对象指针不用于执行。缺报价、旧报价、非法index、训练/范围失效均拒绝。

```json
{"operation":"military.offensive_options","parameter":1,"secondary":0,"world":2,"action_revision":22,"reason":"查询当前边界公开目标"}
```

返回候选包含parent_id、province、controller。PlayerSession将查询结果与上下文放入offensive_options；创建使用原观察中的候选index，不能照抄本例版本。

## 真实原生路径

验证COrderNewFrontCommand表2a0b908、factory18406b0、ctor1839a50、Check184e1f0、Execute1848fe0及相关代码。构造参数包括本国军队、32位省份数组、真实父计划、全部显式本国师指针、普通模式三个0标志、同一selectedArmy；不是调用旧NewRoot或直接改计划容器。

构造后检查两个完整军队引用、完整师引用集合、目标省份、parentID和所有模式位。经原版Check和队列执行。实际确认须同时保留原父计划并出现新增辅助目标节点和非辅助目标线节点，不以命令已排队当成功；部分创建或读取错误不伪报完成，不盲目重发。

`military.observe.armies.targets[].battle_plan_tree`提供本国原生订单关系图：id、native_type、auxiliary、execution_enabled、provinces、children、secondary_children。两种children是原版两类关系数组，不硬解释为唯一父子树；orders_count仍是军队原根数组计数，不等于图的节点总数。图有数量/归属/类型/省份边界并参与action_revision，不读隐藏敌军。

## 实机结果（2026-10-27）

预告重启后，PID91148/world2恢复私有槽68至1936.12.6.2。原军队0000024500000035为3师、原根计划1指向本国边界省11366/317，停止执行。

公开候选为丹麦控制的332、11251（country25）。父模型选择332作为现有边界的单省规划目标，不宣战、不执行计划、不宣称战果。原版创建回执OK，日期不变；真实关系如下：

- 根1：本国省11366/317，children=[4]，secondary_children=[2]。
- 辅助2：type2、auxiliary=true，目标332。
- 线3：type2、auxiliary=false，目标332。
- 连接4：type1，省份路径11366→332，children=[3]。

独立外部只读核对全部4节点、关系、目标332控制国25，与公开JSON相同；全部execution_enabled=false。6项保护检查：旧/已消耗报价拒绝、已有进攻辅助节点时新候选为空、空报价创建拒绝、v2别名拒绝、零choice拒绝、旧revision拒绝，原关系图与本国部队位置不变。新存69，不覆盖68；明确说明后同日期载入69，原4节点关系、停止状态、本国部队位置与独立读取均相同（world2→3）。不宣称所有派生经济/军事缓存均跨读档相同。

304项Python、21项观察、15项实际九参数命令构造函数体夹具通过。夹具模拟原生工厂/构造，不代替游戏ABI；真实游戏结果另记录。报告test/reports/20261027_offensive_orders/。

## 测试宿主保留上限

run_time_host每个发布版本仍采样，但live.json只保留最近256份快照，同时记录sample_count/sample_limit/dropped_samples，明确不再假装完整历史。它不改变游戏观察协议或玩家状态。本次实际计数591、保留256、丢弃335，ledger约1.46MB，errors为空；10000份合成快照测试同样有界。此项去除无限快照保留，不等于所有长期内存问题均已解决。

## 后续缺口

受限单组删除、删除后重建编辑及非辅助子节点开关已另行实测，见[计划管理](plan-management.md)。多省折线、原地编辑和更广军队类型仍未完成。每节点实际成员与指定师分配已有[计划分配验收](plan-assignment.md)，真实宣战/原版计划接战及首省占领已有[实机证据](war-declaration.md)。现有根计划执行开关仍按原版语义可能传播到子计划，但本轮没有启用它；创建成功不代表已攻击、占领或获胜。

候选与邻接项的[公开省份信息](public-province-context.md)提供原版名称、州、胜利点及分别的owner/controller，避免模型只按数字ID盲选；不读取隐藏敌军。

需要保留分兵防守时，使用独立的[指定参与师进攻](selected-offensive.md)，不要给旧offensive_create附加名单并期待它生效；旧动作仍选择全部军队成员。

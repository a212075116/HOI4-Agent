# 原生作战计划执行开关

## 当前范围

新增 `military.plan_enable`（opcode57）与 `military.plan_disable`（58），使用原64字节v1请求。参数parameter是当前本国军队目录index，secondary是该军队已观察到的前线根计划id。不是全军执行按钮，不接受id0；最初仅支持直接前线根计划；当前也支持已观察到的本国非辅助type1/type2子节点，传播与实测范围见[计划管理](plan-management.md)。普通、成员均归本国、非训练军队限制仍保留。

military.observe的armies目录按绑定可用性声明操作；frontline_roots.orders新增execution_enabled，参加军事签名和action_revision。模型必须先读状态，不能用旧军队索引/未知计划/缺字段替代。已是目标状态的请求拒绝，不伪称又执行了一次。

```json
{"operation":"military.plan_enable","parameter":1,"secondary":1,"world":2,"action_revision":22,"reason":"执行已观察到的本国计划"}
```

示例ID与版本只能来自当前观察。停止使用plan_disable，同一组参数；模型入口沿用PlayerSession，无截图、坐标、键鼠或控制台。

## 原生路径与安全边界

批准构建下验证COrderExecuteCommand类型2a0c330、factory18403b0、ctor1838e80、Check184dce0、Execute1846450及原版计划设置函数1047610的文件/加载代码。工厂和构造后的军队完整64位引用、指定orderID、enabled及includeSubordinateArmies=0均核对，再经原版Check和队列执行；不直接写计划标志。

执行后重新读取同一完整军队ID和指定根计划的原生+248状态，确认后才完成。成员所有权、训练、计划归属、暂停、世界、版本、期限和单人门仍保留。未知绑定关闭能力，不回退裸写。

禁用跨军队从属传播参数不等于禁用原版计划内部子命令传播；原函数可能按原版规则处理该计划的子命令。本次只有一个根计划，不声称所有嵌套层级已验收。

## 实机证据（2026-10-27）

原主线PID104096正常选择现代机动作战国策4332，新存67，日期仍1936.12.6.2。预告重启后PID108324恢复67，完整军队0000024500000035（3师），根计划1，前线引用0000000300000042。

PlayerSession向原版提交enable及disable，观察false→true→false，两个回执OK、零小时、暂停；计划几何/本国部队位置不变。6种实际拒绝：已停计划再停、未知order999、未知army4096、原始v1 order0、v2单位别名、旧revision。前三CONTEXT_UNAVAILABLE，order0/v2为BAD_REQUEST，旧revision为REVISION_MISMATCH，独立原生读取确认未改变状态。新存68不覆盖67。

291项Python、21项观察、11项实际构造函数体夹具通过；构建成功，继承trigger_reg.c有既有符号比较警告1项。夹具模拟工厂/构造，不冒充游戏ABI；原版游戏实测另有回执及状态证据。报告：test/reports/20261027_plan_execution/。

## 仍缺什么

受限单省进攻计划创建及关系观察已另行实测，见[进攻规划](offensive-planning.md)；受限子节点开关及删除后重建已另行实测；更广进攻线原地编辑、战时推进/停止效果、海军入侵、空降、元帅与更广计划类型、完整正常玩家未完成。当前开关成功不证明进攻、占领或胜利，未宣战或读取隐藏敌军。

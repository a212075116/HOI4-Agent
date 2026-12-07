# 按本国师查询普通行动候选

## 用途

military.observe的ordinary_movement_options仍为最多128项、每省一个代表师的总览；ordinary_options_complete=false不等于未列出的师或目标非法。

新military.order_options按完整本国师引用查询其全部一跳邻接，最多128项，不受其他省份占满总览或同省代表师影响。没有扩大所有帧的全局候选上限。

## 调用

```json
{"operation":"military.order_options","parameter":0,"secondary":0,"unit":"UNIT_FULL_16_HEX","world":WORLD,"action_revision":REVISION,"reason":"查询准备指挥的本国师"}
```

占位值取当前观察。原生opcode67仅接受72字节v2完整身份请求，parameter/secondary必须0；拒绝v1别名、空引用、非本国已控制单位。

CLI：python tools/act.py --host HOST --pid PID military.order_options --unit UNIT

military.observe.ordinary_orders提供版本1方法目录；旧DLL缺方法时客户端关闭，不试发未知操作。查询在单人暂停、匹配世界/版本、无忙碌动作的游戏线程执行，输出临时文件原子发布。

## 响应与后续动作

返回available、complete、capability_catalog_version、unit、from、options与client绑定的session/world/action_revision。每项包含本师完整身份、原省、目标、公开归属/控制/连接类型、正常移动/攻击资格、已有原版单段估计及公开地图名称/胜利点。没有敌军扫描或隐藏战斗情报。

总览和单师查询共用OrdinaryOptionJson，仍走原版命令Check和路径预检；预览不提交命令。仅当前本国拥有且控制的MilitaryRead目录可选，不接受内存地址。失败不发布complete=true文件。

PlayerSession及episode.apply_decision把结果保存为ordinary_order_options。存在该报价时，普通移动/攻击必须匹配同一师、原省、当前上下文和原版允许目标；旧报价、其他师、截断/重复/损坏行拒绝。其他动作后不保留报价，需重新查询。原生执行也重新核对当时真实对象与资格，不用缓存指针。

## 验证与边界

证据在test/reports/20261027_unit_order_options：旧DLL方法关闭、完整引用选择/协议夹具、客户端上下文/传输/会话测试及实际指定非代表师行动分别记录，夹具不冒充实机。

后续已接通本国控制但敌方所有占领区的普通移动，见[占领区移动](occupied-land-movement.md)；仍保留原版路径与命令检查。查询允许列出正在移动单位的邻接，但当前普通动作资格仍可能全为false。行动回执不是到达、占领或胜利证明，必须自然推进后复核。

## 实机验收

旧DLL在opcode发送前明确返回NATIVE_METHOD_UNAVAILABLE。恢复已预告的槽104（1937.11.3.2）后，新PID110240/world2中，装甲4594的全局总览候选为0且总览不完整，单师查询却完整返回5邻接；独立只读地图数据逐项一致。

五次查询及八种原生身份/协议/上下文错误检查后，军事状态、日期和行动revision不变。311项实际选择/协议夹具仅作夹具；客户端12项覆盖上下文、完整身份传输及PlayerSession报价消费，不代替实机。

父模型实际使用该报价给非代表装甲4594、同省后备装甲05及步兵03正常下达Aarhus攻击，七天后原版战斗成员确含三师。再用原总览0候选的西侧步兵20c查询并加入，取消疲劳步兵03及装甲4594，三天后战斗成员确为05和20c。当前仍未攻下Aarhus，原版提示占优但不作为结果保证。贫乏补给仍是作战问题，不用查询接口掩盖。最终槽106为1937.11.13.2。

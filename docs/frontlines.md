# 原版防御前线与自动部署

## 当前能力

2026-10-27：已实机完成本国战区陆地边界段查询、原版首次前线根订单创建、原版AI自动路径及三师真实到达、按订单ID删除、保存恢复。
没有用单师移动冒充前线；没有屏幕坐标、鼠标绘线、隐藏敌军读取、宣战、进攻线或瞬移。

## 观察—下令

1. military.frontline_options：parameter为当前本国army目录序号、secondary=0。
2. 返回当前army_id/index、can_create、options及context。每项给出原生front_ref、section、当前本国省份序列及公开陆地相邻控制国/边数。
3. military.frontline_create：parameter保持同一军队，secondary为刚返回的候选序号。
4. 军队目录frontline_roots.orders列出实际根订单ID、front_ref、section及完整比例范围。
5. military.frontline_delete：parameter为当前军队序号、secondary为当前该军队已观察的前线根订单ID，不是候选序号。

```json
{"operation":"military.frontline_options","parameter":1,"secondary":0,"world":2,"action_revision":22,"reason":"读取本国军队可用的陆地边界段"}
```

```json
{"operation":"military.frontline_create","parameter":1,"secondary":4,"world":2,"action_revision":22,"reason":"为三师军队选择短边界防御段"}
```

上下文与序号须来自真实观察，不能照抄。均不接受unit字段；原64字节v1布局不变，opcode54/55/56。
名单绑定session/world/action_revision/完整armyID；原生再次读取边界，摘要核对省份序列及公开相邻控制国，拒绝变更后的边界数据，不只相信旧序号。

## 原版语义

第一次建线是COrderNewRootCommand，不是给已有父订单增加子线的COrderNewFrontCommand。
候选来自本国师所在CTheatre的CFront/CFrontSection，由引擎生成边界；使用引用和段ID，不猜世界/屏幕坐标。
全段范围固定0..100000。普通军队采用原UI中该军队传播标志为false的模式，不用工厂默认模式代替UI参数。
本轮目标军队平坦、未训练且原先无订单；构造包含明确列出的全部本国师，原版执行内部继续做分配与调动。
创建回执验证真实根对象，不表示所有师已部署；到达、路径清除及战备需后续观察。

已存在订单时不静默附加或替换，can_create=false。当前只处理首次全段防御前线，未开放部分比例、多段合并/编辑、进攻线、战斗计划执行或元帅层级。
当前其他军队训练/换将接口仍有各自的无订单范围限制，不能因为本页新增前线就推断所有组合均已支持。
删除针对本国军队已观察的type2根对象，走原版删除命令；不以清零数组模拟，不承诺删除会撤销已发生移动或把部队送回起点。

## 地址及所有权依据

- 本构建批准SHA仍为7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5，未知版本关闭。
- COrderNewRootCommand RTTI0x2a0bc28；工厂0x1840750、段对象构造0x1839fa0、Check0x184e280、执行0x18499a0。
- 构造核对军队引用+0x28、全成员引用数组+0x30/+0x3c、front_ref+0x48、段ID+0x50、起止比例+0x58/+0x60及模式+0x6c。
- COrderDeleteCommand RTTI0x2a0b138；工厂0x18402e0、构造0x1838c10、Check0x184dc90、执行0x1846000。
- 自有命令失败即按原析构释放；成功经既有客户端队列。COrderInstance归属、ID、类型及几何参与后续读取/版本核对。
- CTheatre+0x50/0x5c指向本战区front列表；段父引用、类型、本国控制省份和合法陆地邻接均重新核对。邻接读取只取公开省份/控制国，不读敌军实体。

## Evidence → Finding → Path

| Evidence | Finding | Path |
|---|---|---|
| options-state.json | 本国当前有11个合法陆地边界段；4号段[11366,317]仅邻接公开DEN25 | 模型选两省短边界，适合当前三师军队，不按鼠标位置猜线 |
| created-reference.json | 实际type2根ID1，front3/section1，比例0..100000、mode0，归属245 | 原版创建真实订单，不是仅UI图标或入队回执 |
| after24-reference.json、movement-player/session.json | 首个24h上限在2h因名单组织度9999触发；三个师已由原版AI产生317/11366路径 | 10%阈值会命中战略转移预期平台，未记作失败或满部署 |
| arrival-results.json | 模型明确改用和平转移5%阈值并保留战斗/全局检查；再运行72h，三师均到317/11366且路径为0 | 原版AI部署确实发生，未发送单师移动命令 |
| guards.json、duplicate-root-guard.json | 旧名单、未知订单/军队、错误师包及已有订单时重复创建拒绝 | 不悄悄覆盖已有计划，拒绝时独立字段不变 |
| deleted-reference.json | 原版删除后根列表为空，日期不变 | 支持按真实订单ID撤销，不伪造源码回滚为战局回退 |
| save62-hash.json、restore62.json、final-reference.json | 明确恢复62后world2→3，1936.8.11.10不变，根1与三师到达位置仍在 | 删除验证分支未替代部署好的主线结果 |

证据目录：test/reports/20261027_frontlines/。274项Python（新增8）、24项实际构造/所有权/摘要夹具、21项观察回归通过。
主线累计74自然小时；恢复不计入模拟。当前德国未参战，前线朝向丹麦不等于宣战或进攻；组织度约26%～33%，不是满战备。
进攻、真实战斗、部分边界/多线、非本国控制/海上/盟友/元帅、边界变更后的更广实机及GUI视觉仍未验收，完整非视觉玩家仍未完成。

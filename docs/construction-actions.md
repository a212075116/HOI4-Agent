# 当前国家经济与正常建设队列

## 已验证范围

construction.observe返回当前国家工厂数、自有地区的民用建设可选性及建设队列。
construction.queue通过原版CAddConstructionCommand检查和正常网络/UI命令队列添加一个等级，不直接给工厂、不瞬间建造。
实机CHI读取民用16、军用11、可用民用6；在返回的自有地区595选择民用工厂后，原版自动分配6个工厂。
自然推进24小时，已生产工作量从0增至3570000，民用总数仍16；最终暂停。
独立的进程外只读实现核对工厂数、队列地区/类型、分配数量及工作量，与插件数据一致。
完整生产、贸易、外交、军事及自主模型策略仍未完成。

## 操作

使用本仓库私有host与时间接口的启动方式，实际PID由宿主打印：

```powershell
python tools/act.py --host <私有HOST> --pid <PID> construction.observe
python tools/act.py --host <私有HOST> --pid <PID> construction.queue --location <查询返回的地区ID> --building <civilian_type或military_type>
python tools/act.py --host <私有HOST> --pid <PID> time.advance --hours 24
python tools/act.py --host <私有HOST> --pid <PID> construction.observe
```

地区和建筑ID必须来自当前查询，不把本次595/20013当作通用常量。
只允许当前玩家国家自有地区，暂停、单人、原版控制就绪、会话/作用域/版本/期限正确时提交。
当前每次只加一个等级，仅允许industrial_complex和arms_factory；同地区同类型已有队列时拒绝重复追加。
民用建设及其自然工作量已实机通过。另在1.19.4.2私有德国局自然建成两座军工：地区59等级5→6、地区60等级2→3，总军工57→59；证据见test/reports/20261110_research_replace。

## 数据含义

| 字段 | 意义 |
|---|---|
| civilian_factories / military_factories | 按原版对应触发器取值公式读取的当前国家工厂数 |
| available_civilian_factories | 原版可用民用工厂口径，不强行等同所有经济子口径 |
| civilian_type / military_type | 原生建筑符号，逐次从建筑数据库名称匹配 |
| locations | 当前国家拥有的地区ID；can_queue_civilian由原版命令检查判定 |
| queue.location / type | 原生建筑引用转换得到的地区及建筑符号 |
| queue.progress_raw | 原版序列化produced工作量，固定点原值，不是百分比或已完工数量 |
| queue.to_repair | 原版修复计数，不误当新建设数量 |

查询只针对当前国家，没有任意国家、地址或函数参数。
观察共享区仍为v3/112字节，新增能力位512，旧未知标志客户端会拒绝；请求和回执仍各64字节。
请求语义为地区ID和建筑符号，不是屏幕坐标。工厂数、队列位置/类型/工作量参与action_revision。
查询与写操作权限分离，原版控制被阻塞时不能靠查询权限提交建设。

## 原生路径与边界

科研默认工厂是分配并返回对象；建设不同：从RTTI引用定位原地构造器，从克隆见证提取分配器，分配0x50后原生构造。
构造后仅填国家、地区、类型、一个等级和原生队尾放置枚举1（command+0x4c）；枚举0会插队首，不能当作追加；调用原版命令检查时显式传空错误字符串参数。
原版检查返回失败则原生析构释放；提交后队列拥有对象，不重复释放。
回执以随后实际匹配队列确认，不把已入队说成建筑已经完工。
字段布局和部分只读入口仍限定当前验证exe SHA，未知版本关闭，不宣称跨版本自动兼容。
只读查询中的临时命令构造/检查不修改建设状态，但会使用并释放原生对象。
仅供本机单人私有测试host；不是远程授权服务，也不抵御同账户调试者。

## 验证与已纠正的错误

目录test/reports/20261025_construction/，当前实机通过在resumed-actions/result.json及live-final。
原始verified-actions保留失败：独立校验器曾将建筑的状态/定义指针顺序读反，并把受损工厂字段误当分配数量。
纠正后在同一存活进程、同一已确认队列上续验，没有重发已完成的建设请求；resume来源和原始回执保留。
先前一次校验早于游戏接口建立而返回BRIDGE_NOT_AVAILABLE；确认原进程仍存活后重读，不因观察超时重启。
早期把队列speed字段误叫progress；原版序列化符号明确speed/produced/active_factories等含义后已纠正。
初次建设已成功但CLI误读取查询JSON而报错；核对实际回执/队列后没有盲目重发，查询与写动作路径已分开。

```powershell
python test/modules/agent_bridge/verify_construction_actions.py --host <私有HOST> --pid <PID> --report <全新目录>
python test/modules/agent_bridge/run_load_boundary_replay.py --scenario construction --output test/reports/construction_fixture
```

--resume仅用于核对同一PID/host里此前已确认请求，不能用作新请求的自动重试。
夹具不是游戏验收。实际军工建设、完工跨级、菜单/存档切换、长期运行及多人尚未验收。

选址观察的实际建筑等级、缺失槽位/造价边界和独立核对见[建设决策信息](construction-decision-info.md)。

多项目实机发现并纠正了默认插队首：后续construction.queue明确追加队尾，不提供隐式抢占或未声明的队列重排。历史错误场景与纠正证据见建设决策信息。

民工消费品、贸易等分配与未分配数量见[资源与民工](resources-and-factories.md)，不要将已投入施工的工厂重复当作空闲。

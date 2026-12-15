# 当前国家装备生产观察与正常分配

## 已验证闭环

production.observe读取当前国家军用工厂、可用工厂、合法拥有的装备设计和现有军用生产线。
production.create用原版CAddProductionLineCommand建立设计对应的生产线；production.assign用原版CAddProductionLineFactoriesCommand分配工厂。1.19.4.2 候选适配及实机范围见[新版生产线](version-1194-production-create.md)。
都经原版检查及正常UI/网络命令队列，不赠送装备、资源，不瞬间生产，不直接写生产进度。
实机CHI步兵装备线2厂调至3厂；合法火炮设计创建新线，原版默认1厂后调至2厂。
自然推进24小时后火炮剩余工作从0增至68400，仍暂停；独立外部只读实现核对相同设计、生产线、工厂和工作量。
这不是完整国家经营或自主作战完成证明。

## 使用

沿用私有host和当前PID启动方式，不能对正式游戏或正式存档运行：

```powershell
python tools/act.py --host <私有HOST> --pid <PID> production.observe
python tools/act.py --host <私有HOST> --pid <PID> production.create --equipment <查询返回的设计序号>
python tools/act.py --host <私有HOST> --pid <PID> production.assign --line <查询返回的线序号> --factories 2
python tools/act.py --host <私有HOST> --pid <PID> time.advance --hours 24
python tools/act.py --host <私有HOST> --pid <PID> production.observe
```

使用当前查询的序号，不把示例火炮设计5或线3当作所有局通用值。
只允许当前国家拥有的设计及生产线，单人、暂停、原版控制就绪、会话/作用域/版本/期限正确时提交。
assign为绝对目标数量0..max_factories（上限由实时defines与单线GetMaxFactories()决定，原版常规军工150、铁道炮5，支持MOD覆盖），内部算差值交给原版命令；增配不超过原版可用军用工厂。传0时直接调用原版删除产线命令移除该产线，不保留0工厂产线。
create目前只支持原版军用线分类，不支持海军/运输船；已有相同设计线时拒绝重复创建。
原版create可能默认分配1厂，不把创建误当零分配；随后从真实状态观察再选择目标数量。

## 数据与语义

| 字段 | 意义 |
|---|---|
| military_factories / available_military_factories | 对应原版当前国家工厂触发器公式 |
| equipment_choices | 当前国家拥有设计的本局序号、内部/自定义名称、军用线支持标记 |
| lines.line | 当前本国列表中的序号，不是地址，列表变化后须重读 |
| line_id / equipment_id | 原生引用完整64位值，以十六进制字符串保留；写请求不接受外部引用地址 |
| requested_factories / active_factories | 原版请求与实际有效分配数量，不混用 |
| produced_raw | 当前单件累计工作剩余量，会在完成一件后回绕，不是累计装备数量 |
| speed_raw / cost_raw | 原生速度/成本固定点原值，不编造百分比 |

步兵线24小时后剩余量19000降为10966，是按单件成本43000循环生产，不应错误判定没有进展。
本次强验收选新建火炮线，在单件成本350000内观察0到68400的明确增长；未声称已核对装备库存累计产出。
查询与写权限分离。新增能力位1024，v3数据布局不变，旧未知标志客户端拒绝。请求/响应仍64字节。
工厂目标、线引用和剩余工作参与action_revision；它仍不是所有国家数据的全局并发版本。

## 原生路径与所有权

RTTI选择两个正常命令类；默认分配工厂/原地构造器、检查、原生队列沿用已验证绑定方式。
每次从当前国家列表解析序号和真实引用，不能通过外部设计/生产线指针控制其他国家。
分配前调用原版命令检查；提交后队列拥有对象，拒绝前由原生析构释放，不重复释放。
回执等待实际设计线或目标工厂数量出现，不把发送成功直接当成生产完成。
字段布局和部分分类入口仍限定当前验证exe SHA，不宣称后续版本自动兼容。
未知构建或原版控制阻塞关闭能力，不强改就绪位，不回退视觉。

## 实测记录与纠正

目录test/reports/20261025_production/，最终实机结果verified-actions与live-final，含独立read_production_reference。
早期误用建设线列表0x70，得到空装备线；跟踪原版创建路径后改为专用0x58列表，原始空列表记录保留。
基础设计的自定义名称可能为空，按原版类型名称回退，不把空字符串当不存在装备。
逐个原版分类谓词限制军用设计，不把海军设计创建后却等待军用线确认。
初期绑定、迭代构建记录保留，不用纯映射PE/合成输入冒充实机。

```powershell
python test/modules/agent_bridge/verify_production_actions.py --host <私有HOST> --pid <PID> --report <全新目录>
python test/modules/agent_bridge/run_load_boundary_replay.py --scenario production --output test/reports/production_fixture
```

非法线、重复设计和不支持的海军设计已实机拒绝。多人只有拒绝政策/代码分支，未建真实多人环境。
其他军用分类、海军/改装/租借、完整库存产出计数、长周期、跨读档及自主策略循环仍需扩展与验证。

活跃工厂平均效率、零活跃工厂语义及读档速率缓存的边界见[生产效率](production-efficiency.md)。

本国资源池、生产线供给/缺口及仍未接通的贸易操作见[资源与民工](resources-and-factories.md)。

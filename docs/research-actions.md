# 当前国家科研观察与正常选择

## 已实现的闭环

通过结构化查询取得当前玩家国家、科研槽和原版判定可研究的候选科技；模型按ID选择科技，插件构造原版CSetResearchCommand并提交正常命令队列。
不调用研究作弊控制台、解锁效果或直接写科研进度。完成回执表示槽位已观察到所选科技，**不表示科技研究完成**。
CHI初始测试局有2个槽，552个科技状态；首次查询返回47个可研究候选。
实际选择basic_machine_tools和construction1，暂停时确认分配，再自然推进24小时；两个进度均增长且最终暂停。
进度同时经独立进程外只读实现核对，不把合成夹具当成游戏结果。
完整国家经营、作战及自主模型策略循环尚未完成。

## 使用

准备与启动沿用[时间接口](time-actions.md)的私有host流程，读取宿主打印的实际PID：

```powershell
python tools/act.py --host <私有HOST> --pid <PID> research.observe
python tools/act.py --host <私有HOST> --pid <PID> research.start --slot 0 --technology <候选返回的ID>
python tools/act.py --host <私有HOST> --pid <PID> time.advance --hours 24
python tools/act.py --host <私有HOST> --pid <PID> research.observe
```

必须从当前查询选择ID，不把本次337/370写成通用科技常量。可使用tools.act.act的同等结构化Python接口。
研究选择要求暂停、单人、当前有效世界/版本、原版控制就绪；`research.start` 对占用槽位、无效ID、重复研究和原版不允许的科技拒绝。已验证新版上需明确使用 `research.replace` 替换占用槽位，见[科研替换](research-replacement.md)。
不开放任意国家、脚本、控制台、函数地址或指针参数，只能操作当前玩家国家。

## 返回数据

research.observe是只读语义查询，通过独立的受限文件端点调度到指定游戏线程，不是模拟GUI点击。
观察共享区仍为v3、112字节；新增能力标志256，旧v3客户端遇到未知标志会拒绝，不错位解析。
根共享快照的player_country.tag仍为null，国家文本在本查询的research.country.tag提供。

| 字段 | 意义 |
|---|---|
| country.id / tag | 原生国家标识及当前国家三字母文本；本次为38/CHI |
| slot_count / slots | 最多16个当前国家科研槽，含槽序号、科技ID/名称、原始进度与储存研究量 |
| progress_raw | 原生固定点工作量，不是百分比，不编造总成本或剩余天数 |
| bank_raw | 槽位原生储存研究量；开始研究时由原版消耗，非插件赠送 |
| candidates | 最多256项原版CanResearch判定通过的科技，包含ID和内部名称 |
| catalog_complete | 是否遍历完当前国家科技表；false时不能声称已列出全部候选 |
| signature | 对当前国家槽位/选择/进度/储存量及新成本上下文计算的观测签名 |

签名参与action_revision，选择研究时即使游戏暂停，旧版本也会失效；它不是所有经营数据的全局并发版本。
capabilities.research.available表示查询可用，start_available还要求原版控制就绪；查询不能被误当成写操作权限。
正常动作列表增加research.start；research.observe列在queries中。原版控制被阻塞时保留查询但拒绝选择，不强改就绪位。

## 原生绑定与所有权

- 构建身份继续严格限制为已验证exe SHA；未知构建关闭此能力。
- 命令类型、科研槽、科技状态/定义采用RTTI定位及加载对象检查。
- 从命令检查方法的调用见证推导当前国家访问、科研管理器及CanResearch入口。
- 从克隆/默认构造的RTTI引用排除克隆器，匹配唯一原生默认工厂；从原版速度操作的队列调用见证推导相同发送函数。
- 每次使用检查相关代码与磁盘一致；字段布局、调用点形状仍限当前构建，不宣称所有后续版本自动兼容。
- 原生工厂分配命令，插件只填经校验的国家/科技/槽参数；发送前再次调用原版命令检查。
- 拒绝前由原生析构释放；提交后队列拥有命令，包括发送拒绝时由队列清理，不重复释放。
- 以随后槽位实际绑定确认请求完成，不把“已入队”伪报为“已完成研究”。

## 证据与回归

目录test/reports/20261025_research/：首次live记录和accepted-actions显示真实选择及自然进度，最终构建另见verified-actions。
独立read_research_reference.py直接核对已验证的序列化/命令字段，仅为开发验收，不是模型任意内存入口。

```powershell
python test/modules/agent_bridge/verify_research_actions.py --host <私有HOST> --pid <PID> --report <全新报告目录>
python test/modules/agent_bridge/run_load_boundary_replay.py --scenario research --output test/reports/research_fixture
```

夹具只证明解析、入队/确认状态机和拒绝，不代替实机。
本轮实机还定位了一个时间回执拒绝问题：强制发布后的时间戳可能新于入口保存的now，旧的无符号相减会下溢。
已在发布后重新取时；clock-before-fix在旧源码失败，clock-after-fix在相同输入下通过。未删除失败的derived-actions记录。
REA打开PE成功但反编译调用超时，分析采用PE/异常展开/反汇编及实机核对，不宣称取得反编译源码。

## 尚未覆盖

跨读档的完整控制就绪和研究命令迟到执行、菜单卸载、立即完成的特殊研究、完整科技目录分页、其他国家/多人实机及长期运行仍需验证。
当前仅覆盖正常初始单人局；不得凭这些通过项声称完整自主游玩已经完成。

[科研决策信息](research-decision-info.md)新增年份、原生日历超前天数、完成阈值、工作比例与部分前置关系，已用于基础机床完成后的实际选择；不是完整速度/加成ETA。

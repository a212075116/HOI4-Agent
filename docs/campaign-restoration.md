# 私有战局恢复：原版启动流程

状态：原版加载后的启动命令已实机恢复控制；本篇是固定私有诊断链路；新独立[campaign.save](campaign-save.md)已接入，[campaign.load及会话重绑定](campaign-load.md)也已实机通过。
完整返回菜单、卸载、正式用户存档支持及广泛外交/战争决策仍未完成；有限同构建私有文件跨进程恢复见加载文档。

## 为什么不能只读文件

原版savecheck及直接LoadSaveFile返回成功后，GameState+a39会从1变为0。
观察可重新发布，world incarnation增加，但原版时间控制谓词仍返回阻止。
因此“能观察到读档内容”不等于“可继续游玩”。旧只读读档验收范围不扩大。

## 正常启动路径

- 原版加载界面回调0x1dea910在成功加载后，通过原生分配器申请0x28字节。
- 调用0x163c190构造CStartGameCommand，RTTI主表0x29e6008。
- 通过app虚表槽17取得原版客户端，用0x2250b00交付命令；拒绝时队列也负责释放。
- 命令Check为槽9；Execute槽10在原生执行后调用app槽80。
- app槽80是0xddc350，执行完整启动准备，再调用0xdd9b20完成活动战局初始化。
- 插件不写GameState+a39，不直接调用该字段的setter，不绕过原版操作谓词。

新NativeAdapter_LifecycleDiagnosticStart仅用于固定诊断：精确构建SHA、RTTI、原生代码、调用位置、app身份及非运行态全部核对。
原生内存所有权保留给游戏；检查失败且尚未入队时用原版删除析构，入队后不重复释放。

## 诊断输入边界

已有HOI4_AGENT_BRIDGE_DIAGNOSTIC_ROOT必须显式开启，exe和userdir必须在本仓库test/reports。
固定1/2/3仍分别是savecheck、加载Test_01、再次加载Test_01；4为旧resign探索。
新增单字节s仅在1/2/3成功加载后允许，每个阶段最多一次，只把StartGameCommand交给原版队列。
多人、非法序列、额外字节、未批准构建均拒绝；不接受任意控制台、文件名、指针或脚本。
“已入队”不等于完成；验收必须等原版控制可用，再执行正常行动。

## 实机证据与限定

证据目录：test/reports/20261025_normal_load/。

| 证据 | 结果 | 限定 |
|---|---|---|
| command-identities.json、原版反汇编 | 确认StartGameCommand及app槽80完整启动链 | 不代表已支持任意版本 |
| live/live.json、after-start-time.json | PID90912在诊断读档后恢复原版控制，world=2自然推进1小时 | 首次实验，非公开接口 |
| restore-check/result.json | PID85892选择basic_machine_tools，保存后推进24小时，再加载恢复科研与日期；旧world请求被WORLD_MISMATCH拒绝 | 首次整体验证最后一个断言过强，原始报告保留为失败 |

上述最后断言错误地要求读档后仅1小时科研也必须增长；游戏科研按日结算，1小时内保持110000是正常结果。
验证脚本现改为该小时不倒退，并要求恢复前完整24小时确实增长；不会把原始失败报告改写为通过。
恢复前科研110000→220000，恢复后110000；空槽储存科研200000→100000，日期60759395→60759371。
accepted-supplement.json对保留的原始记录逐项复核，并独立匹配实际会话后的读取，不更改原始失败结果。
读档后的1小时正常行动成功、日期60759372；随后另用持续模型会话作独立继续游玩验证，证据在model-after-restore/：当前模型实际提交2次决策，选择空槽construction1并自然推进24小时。
最终日期60759396，两项科研均220000，独立读取与会话一致；world保持3，暂停确认，正常关闭exit=0。

新增原生请求回放start-fixture-final/result.json覆盖6项：阶段1启动、重复拒绝、阶段2启动、多人拒绝、额外字节拒绝、错线程不消费请求。
此回放使用实际诊断请求源码和模拟引擎，只证明请求边界；真实ABI与恢复行动由上述实机证据支持。

## 复现

使用全新隔离host/userdata，启动带--with-lifecycle的run_time_host.py，再执行：

```powershell
python test/modules/agent_bridge/verify_playable_reload.py --host test/reports/FRESH/host --pid PID --output test/reports/FRESH/restore-check
```

该脚本仅用于上述固定私有验收；Test_01/Test_02预先存在就拒绝，不覆盖正式存档。
所有游戏行动来自结构化端点，不使用视觉、键鼠或作弊指令。

## 下一步

独立[campaign.save](campaign-save.md)已接入；受限[campaign.load](campaign-load.md)已接入，包含完成回执、世界切换与会话重新绑定。
独立保存不再依赖savecheck；Bridge槽加载和有限私有文件跨进程恢复已单独实测；完整卸载仍未完成。
地图计数图标的用户报告仍未视觉验收，不以本次恢复控制成功替代GUI验收。

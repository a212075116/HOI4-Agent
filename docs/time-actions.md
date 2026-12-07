# 观察v3与类型化时间操作

## 已验证的最小闭环

当前模型/客户端已在独立CHI进程中执行time.pause、time.advance(1)、time.advance(2)，分别获得回执并观察真实日期。
原生时间从1936.1.1.12自然推进到15；完成后暂停，等待后raw保持不变。没有直接写日期、资源或调用作弊控制台。
这是首个正常玩家操作闭环，**不是完整自主游玩**；科研观察/选择已有后续[实机接口](research-actions.md)，后续生产/军事接口与持续模型会话已有独立证据，但更多外交/军事玩法及完整自主循环仍缺。

## 使用

先构建，只准备全新的本仓库test/reports子目录；Steam应运行，无其他hoi4进程：

```powershell
python tools/prepare_test_host.py --host test/reports/time_run/host --userdata test/reports/time_run/userdata
python test/modules/agent_bridge/run_time_host.py --host test/reports/time_run/host --report test/reports/time_run/live
```

宿主会自动以-start_tag=CHI启动，打印PID；在另一个终端使用该实际PID：

```powershell
python tools/observe.py --pid <打印的PID>
python tools/act.py --host test/reports/time_run/host --pid <打印的PID> time.pause
python tools/act.py --host test/reports/time_run/host --pid <打印的PID> time.advance --hours 1
```

在live报告目录创建stop.request，会让拥有进程句柄的宿主正常请求关闭；不会kill。owner-seconds=0时监测异常不应关闭游戏，异常类型会记录；有界宿主仅期限到达或显式stop才请求关闭。宿主退出后需独立核对游戏进程，不能假设游戏同步退出。
正常操作端点须额外启用HOI4_AGENT_BRIDGE_ACTION_ROOT=本仓库绝对路径；该宿主脚本已设置。
程序目录和userdir.txt必须位于本仓库test/reports下，否则不开启；未设置开关时观察仍可用、操作关闭。
HOI4_AGENT_BRIDGE_READONLY=1是继承的观察启动开关，负责跳过legacy功能；与ACTION_ROOT组合后不表示整个进程只读。
JSON中的read_only仅描述观察共享区，不描述独立的操作端点。

## 行动契约

| 操作 | 前置条件 | 实际路径与完成条件 |
|---|---|---|
| time.pause | 当前单人上下文、原生控制就绪、有效令牌/版本 | 若未暂停，调用原生暂停方法；验证paused=true |
| time.advance | 上述条件且已暂停，hours为1..24 | 先用原版小时计数器设定停时，再用原生方法设速度5并恢复；原版小时更新到目标时暂停，桥接核对完成 |

advance不直接修改raw；默认并保留原版速度5（原生索引4），不恢复请求前的速度。模型只提交小时数，不逐小时轮询或选择速度。
当前单次允许1..24个整数小时；更长计划按小时分段，不承诺任意月历单位。
原版 pause_in_hours 的底层方法用于设定小时计数器，不执行控制台处理器、不绕过正常时间模拟。
原版小时更新递减并暂停，避免仅在渲染帧末暂停时已经排入下一小时的问题。已有其他小时计数器时不覆盖；失败/超时/载入撤销时尝试解除本请求拥有的计数器，换世界不修改新世界。
帧内采样如发现超出目标，仍返回OVERSHOOT而非伪报精确完成。成功回执后客户端等待同世界的后续暂停发布，见[战术观察](tactical-observation.md)。
请求有最多120秒执行期限，标准客户端使用119秒；超时尽力在游戏帧中暂停并返回TIMEOUT，不当作成功。
冻结/无帧期间无法承诺墙钟硬实时；超过2秒的未知帧间隙会保守撤销作用域，不靠指针相同重新授权。
载入或上下文失效时取消旧请求，不向新战局补执行，也不强行改新战局的暂停状态。
只有completed且code=OK代表成功；cancelled、rejected或其他code均不应当作动作完成。

请求包含发布器创建时间、原生事件incarnation、action_revision、请求ID及期限；不含脚本、地址、键鼠或控制台文本。
state_revision仍是发布序号。action_revision覆盖已观察的日期/国家/时间、科研槽签名、作用域和能力变化；暂停且已观察状态不变时不会因周期发布而递增。周期发布在上次刷新完成后至少等待200ms，不承诺固定5Hz；行动前的强制刷新不受此等待限制。
后续已接入的科研、建设、生产、军事、政治等状态域签名也参与版本；这仍不是全部游戏状态的全局并发版本，新增领域需扩展校验。
重复请求ID不重执行，非法操作/会话/战局/版本/过期/多人/原生控制阻塞均拒绝。

## 传输与协议

- 观察共享区Local\HOI4-Agent-Bridge-observation-v3-PID：snapshot112字节、mapping120字节。
- v2保留为历史协议，v3更换名称和版本，不错位解码、不回退旧命令管道。
- 新增world.incarnation、time.paused、action_revision；时间初版仅有上述两个操作；新增科研查询/选择见科研接口文档。
- world令牌来自首次原生InGame帧、成功文件载入返回、已观察的析构/再进入事件；PID/指针/日期不充当战局编号。
- 覆盖仍有限：实际菜单卸载尚未验证，world_lifecycle_implemented保持false。
- 时间等v1请求64字节，完整部队ID军事v2请求72字节；响应固定64字节AaResponse，定义见action_protocol.h。64位字段完整保留，不能经浮点数传递。
- 本地私有host的reports目录：actions-PID.request，action-PID-十六进制ID.response。
- 临时文件写完再用NTFS硬链接发布；响应写完再原子替换。一个待执行槽，忙时拒绝。
- 客户端遇到响应的短暂共享冲突只重读回执，**不重发动作**；超时保留ID与响应路径，须查询恢复，不能盲重试。
- 此为本机独立测试原型，不是远程服务，也不提供对同账户调试者的安全隔离。

## 原生绑定与就绪限制

暂停查询/切换来自CInGameIdler RTTI槽；速度函数从原版gamespeed处理器的调用见证提取，不执行该控制台处理器。
原版使用另一个app全局别名，适配层从指令提取并验证它与已批准的当前对象相同，不强套同一个RVA。
载入/切换/速度函数的文件与加载字节、槽和当前对象都检查，未知构建关闭；MinHook未改。
暂停/速度函数共用的原版控制阻塞谓词也从两个调用点交叉提取，操作前必须通过，绝不强改就绪位。
低层诊断savecheck返回成功后可能仍被此谓词阻塞；此时保留观察，但时间能力为NATIVE_CONTROL_BLOCKED，原生请求返回CONTEXT_UNAVAILABLE。
上述为时间接口初版范围；后续[受限campaign.load](campaign-load.md)已经通过原版完整启动流程恢复正常控制和模型继续行动，不绕过原版检查。完整卸载及广泛存档兼容仍未验收。

## 证据与复测

目录test/reports/20261025_time/：

| 记录 | 结论 |
|---|---|
| live-1、adapter/result.json | 早期把app别名误当同一RVA，安全拒绝；非时间能力通过记录 |
| live-2与client-first-error.txt | 实际推进成功但首个客户端响应读取有共享冲突；已补只读回执重试 |
| live-verified、verified-actions | 暂停/推进/拒绝及跨读档取消真实执行；失败保留；科研实机另定位强制发布后的旧now无符号相减下溢并修复，旧记录也可能受影响，未回写成通过 |
| post-load-context-recheck.json | 刷新观察后的新请求被CONTEXT_UNAVAILABLE拒绝，不是重发未知结果的动作 |
| live-accepted、accepted-actions | 最终构建实机：正常步骤、拒绝、超时复暂停、真实载入取消/旧令牌拒绝通过 |
| action-fixture-complete | 合成实际C源码：含多人和原生阻塞拒绝、超时复暂停；不冒充实机多人 |

回归命令见run_time_host.py、verify_time_actions.py。--with-lifecycle与--load-cancel显式启用固定私有存档诊断，不是正常Agent行动。
所有实机仅独立单人局；多人真实环境、长期运行、完整菜单生命周期未验收。

## 五档指令式推进验收（2026-10-26）

证据在test/reports/20261026_speed5。第一版仅修改速度，13小时回执后实际多推进1小时，客户端后帧等待超时；原始回执和状态保留，不能算通过。
修正版从原版pause_in_hours命令表提取底层方法，批准构建下交叉校验方法字节和原版小时递减路径。
这只是复用正常时间控制能力，不把控制台字符串作为Agent接口，不直接写日期或调用赠送/吞并类作弊。
七次矩阵13、1、24、1、13、24、1小时均到点暂停，回执/共享区/独立原生日期读数一致，等待后没有继续推进。
当前父模型GPT-6.1 Sol另通过player_session读取结构化状态后提交13小时：CHI的1936.1.5.6→19，1个动作、实际13小时、预算结束确认暂停。
矩阵是固定回归程序，不是另一名玩家模型；模型决策由当前父模型提供。未接入远端推理服务，不要求修改luna-worker模板。

时间推进与显示负载的边界、完成后冷却调度及实机测量见[观察刷新性能](observation-performance.md)。

## 同战局连续性复核（2026-10-27）

- 用户报告新年日期瞬间变为七月。最近回执证明测试启动后执行过 `campaign.load(50)`，从1936.1.1.12恢复1936.7.19.1；这是读档，不是自然推进，也不能证明用户所见7月15日的那次具体操作。
- 必要重启和恢复必须事先说明恢复日期；正常玩家推进不得夹带重开/读档，恢复不能计入自然游玩时长。
- 同一PID84308/world2、不重启不读档执行 `time.advance(6)`：1936.7.19.1到.7，OK，暂停后等待2秒不变。
- 63次只读采样记录的不同raw仅60764136、60764137、60764142；发布间隔最大453ms。五档下发布器没有逐小时发布，不能据此声称逐小时GUI连续刷新或已经排除渲染阻塞。
- 实机记录：`test/reports/20261027_time_continuity/result.json`。GUI连续刷新仍未验收；不通过截图/键鼠建立游玩旁路。

## 非视觉呈现计数（2026-10-27）

- 同PID84308/world2从1936.7.19.7正常推进12小时至.19，耗时约1.98秒；没有重启/读档，结束暂停，并新存私有槽51，槽50未覆盖。
- 使用官方PresentMon2.6.0独立CLI采集ETW呈现时序，无截图、画面识别、注入或键鼠操作。来源：https://github.com/GameTechDev/PresentMon/blob/main/README-ConsoleApplication.md 。二进制只存私有报告，不安装服务。
- QPC对齐请求区间内33次Present，其中31条MsUntilDisplayed非NA；最大呈现间隔489.649ms。前后各2秒分别67/72条呈现记录。
- 这次短时运行没有复现整段不呈现，但半秒级停顿存在；Present调用/显示时延不证明画面内容更新，更不能排除用户此前的长时冻结。不能声称GUI视觉验收通过。
- 原始CSV、QPC区间、状态及保存回执在`test/reports/20261027_present_continuity/`。采集进程先确认存活，CSV结束后核验，未在推进前逐帧验证采集。

带关注条件且不逐小时外部暂停的操作已新增为[time.wait](native-time-wait.md)，旧time.advance的协议与行为保持不变。

## 普通会话禁止混入恢复（2026-10-27）

PlayerSession默认拒绝campaign.load；恢复须由宿主显式开启，参见[玩家会话](player-session.md)。同一PID74704/world2不重启不读档的time.wait(6)实测1936.8.11.10→.16，结束及等待后暂停；不能因此声称GUI内容持续刷新已修复。此前新年→后期的恢复日期变化必须独立说明，不算自然推进。

## 三个月用户现场确认（2026-10-27）

同PID44916/world2从1936.8.11.22自然推进2208小时至1936.11.11.22，未重启/读档/写日期；24小时上限分段执行，期间正常确认一次奥运会新闻。结束暂停并新存65。用户现场答复“推进期间持续变化”，本次GUI内容连续性实测通过；不等于所有场景无卡顿。完整范围与记录见[观察刷新性能](observation-performance.md)。

## 正常玩家入口（2026-10-27修正）

PlayerSession的time.advance兼容决策现在走time.wait默认关注条件，报告native_operation；模型也可直接指定time.wait 1..720小时，不再固定每日暂停。底层act直调的legacy advance仍为1..24小时诊断，不应拿它替代正常玩家带国策/科研/事件暂停的推进。原版五档和到点暂停机制不变，旧DLL长间隔安全拒绝。实测72小时单请求及720小时请求中途国策交接见原生等待文档。

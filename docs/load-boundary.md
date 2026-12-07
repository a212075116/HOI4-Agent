# 载入与卸载边界验证

## 当前结论

原生文件载入已实机验证：单个CHI进程中，原版savecheck保存并载入一次，随后两次载入同一份私有Test_01.hoi4。
观察客户端实际收到LOAD_IN_PROGRESS；三个原生载入均返回true，此后重新采集到CHI、1936.1.1.12。
后两次载入没有改写存档，哈希一致；没有把同进程、同日期或相同指针当作战局身份。
**真实卸载尚未验收，完整world生命周期仍未验收；后续已增加有限原生事件令牌与初始战局时间端点，见[时间操作](time-actions.md)。**
正常关闭与resign试验都未观察到InGame析构事件；resign不能被视为返回主菜单。
失败报告保留，不改写为通过。

## 发布保护

- `NativeAdapter_ObservationLoadTarget`依赖批准的var64组及NSY_LOAD_SAVEFILE。
- 当前构建核对载入函数完整1147字节、入口、AL返回提取和ret，加载内存与磁盘一致才安装。
- 这是当前ABI的保守门，不保证相同长度/指令适用于下一版本；不匹配则不启用观察调度。
- 原生载入返回AL，观察钩子按unsigned char保留，不能沿用继承代码的void返回声明。
- 执行前先发布无日期、无国家的LOAD_IN_PROGRESS；失败后保持LOAD_FAILED。
- 成功返回只允许下一指定线程帧重新采集，不直接宣布旧状态有效。
- 发布与生命周期状态共用SRW锁，防止多写入者破坏seqlock。
- RTTI主表槽0定位删除析构包装器，从其call导出实际析构入口，验证主函数字节后安装。
- 匹配已观察InGame对象的析构入口会先发布WORLD_EXITED；仅经过验证的新InGame帧才可恢复。
- 析构分支目前只完成源码回放与实机安装，**未观察到真实调用**，不声称覆盖所有退出/卸载路径。

## 私有诊断驱动，不是Agent API

`lifecycle_diagnostic.inc`默认不工作。额外设置HOI4_AGENT_BRIDGE_DIAGNOSTIC_ROOT为本仓库绝对路径才允许诊断。
程序路径和userdir.txt必须指向本仓库test/reports内；要求单人、已验证国家上下文及当前精确构建。
固定请求仅允许顺序1、2、3：原版savecheck、载入Test_01.hoi4、再次载入同一文件。
初次发现Test_01或Test_02已存在就拒绝，避免覆盖已有文件；不接受外部存档名、脚本或任意命令。
原版savecheck自行管理其对象；两次显式载入使用原生SaveInfo构造/析构，结果字符串用游戏分配器释放。
附加操作4仅用于resign探索，不表示退出到菜单，更不对模型开放。
这些是诊断持久化操作；观察端点仍然只读，但开启诊断标志后不能称整个测试进程没有游戏状态写入。
本隔离不是OS强制沙箱，也不是防同账户调试者的安全边界。

## 复现

Steam已启动、无现有hoi4进程，在仓库根构建后执行；host/userdata/report都必须是全新路径：

```powershell
python tools/prepare_test_host.py --host test/reports/reload_run/host --userdata test/reports/reload_run/userdata
python test/modules/agent_bridge/run_live_lifecycle.py --host test/reports/reload_run/host --report test/reports/reload_run/result
```

脚本用-start_tag=CHI自动开局，不使用截图/OCR/坐标/模拟键鼠，不附加Frida；正常请求关闭，绝不超时kill。
默认验收范围严格为same_process_private_save_reload_only，不要求进程关闭时一定调用InGame析构。
`--probe-resign`额外要求实际析构事件，目前已知未通过；不是默认读档验收的一部分。

## 证据 → 结论 → 下一条路径

目录：test/reports/20261025_reload/。

| 证据 | 支持的结论 | 不支持/后续 |
|---|---|---|
| catalog.json与PE反汇编文本 | 找到原版savecheck与SaveInfo清理，诊断采用真实引擎路径 | 不是模型控制台接口 |
| live-verified/live.json | 最终构建PID33336，3次载入、6项检查及退出码0通过，含二进制哈希 | 仅验收读档，不包括卸载/行动 |
| live-1/live.json | 首次同进程3次载入、失效/恢复和正常退出通过 | 当时未接析构钩子 |
| live-destroy/live.json | 3次载入继续通过；正常关闭无析构事件，整项未通过 | 不可宣布卸载通过 |
| live-resign/live.json | 3次载入与resign执行；没有析构事件，未通过 | resign不是主菜单卸载证明 |
| adapter-final与load/destroy-replay | 绑定篡改拒绝，合成载入/析构分支行为通过 | 不替代游戏真实卸载 |

下一步应将真实生命周期身份与类型化正常行动结合，优先打通模型→游戏→结果观察；仍须补实际返回菜单路径，不能用2秒过期替代行动时的上下文校验。

## 协议

本记录中的v2为历史布局；当前v3布局见时间操作文档。原因8/9/10分别为LOAD_IN_PROGRESS、LOAD_FAILED、WORLD_EXITED。
旧客户端遇到未知原因会拒绝；请配套使用本仓库tools/observe.py。

## 2026-10-25：运行状态与地图显示复核

证据目录：`test/reports/20261025_campaign/`。这是私有单人诊断，不是完整存档接口验收。

| 证据 | 观察结果 | 限定结论 / 后续 |
|---|---|---|
| context-before.json、context-after-diagnostic.json | 原版savecheck返回成功后，GameState+a39从1变0，world变为2，时间操作报NATIVE_CONTROL_BLOCKED | 低层读档未完成正常运行态恢复；禁止直接写就绪位冒充修复 |
| context-clean.json、snapshot-clean.json | 不启用诊断的干净CHI启动，a39=1、world=1、控制检查通过 | 初始正常启动可用，不证明读档后可继续 |
| military-clean.json、pause-clean.json | 本国师57个；原版暂停回执completed/OK | 师团数据仍在，不证明地图计数图标已显示正常 |
| live-baseline/live.json、clean-ui-context/live.json | 两个私有游戏均正常关闭，exit=0 | 本轮无需强杀，旧PID59936已经退出 |

用户报告地图师团计数显示异常，尚未完成视觉确认，不能标记已修复。
私有窗口1280×720，用户正常配置2560×1600；两者draw_units=yes、counter_color_mode=1、template_counter=0。
分辨率是已知差异，未证明是原因。本轮没有修改GUI资源、正常用户配置、原插件或正式存档。
低层诊断读档后的不完整运行状态也是候选关联，尚未证明其导致显示问题。

下一步沿原版正常加载/开局完成流程恢复运行上下文，再验证保存状态、自然变化、恢复和加载后正常行动。
CStartGameCommand及原版加载界面命令队列已找到，但对象所有权与完整调度尚待验证，不直接调用未知流程。

进程管理以AGENTS.md为准：自行测试可清理核实身份的私有进程；交给用户测试期间不得擅自结束。
上文“绝不超时kill”描述旧脚本当时的实际行为，不是对用户最新规则的替代。

后续已实机验证原版StartGame队列恢复控制，见[战局恢复](campaign-restoration.md)。上节为修复前的复现记录；完整公开存档接口及卸载仍未完成。

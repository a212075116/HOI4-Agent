# 真实游戏基础验收：2026-10-25

## 结论

实际启动4轮游戏；前2轮发现并确认小时少1，后2轮修复后分别使用CHI、GER新局通过基础验收。
这不是自主游玩验收，不包含自然时间推进、同进程读档、世界生命周期或多人。

| 局 | 日期 | 国家ID | 独立标签核对 | 快照 | 结果 |
|---|---|---|---|---|---|
| CHI，修复前两轮 | 接口11时，原版日志12时 | 38 | 第二轮核对CHI | 各12 | 日期语义失败，保留记录 |
| CHI，修复后 | 1936.1.1.12 | 38 | CHI | 12 | 9项基础检查通过，正常退出0 |
| GER，修复后 | 1936.1.1.12 | 1 | GER | 12 | 9项基础检查通过，正常退出0 |

每轮进程均由测试器启动并持有Popen句柄，WM_CLOSE正常退出，没有Frida、超时强杀或视觉操作。
修复后两轮发布序号递增；初始日期保持不变，故没有声称游戏时间自然推进通过。
关闭后客户端明确返回PROCESS_UNAVAILABLE，不继续接受旧快照。

## 实机发现的缺陷

继承的GameDate解码输出小时0..23；原版格式化器把小时余数加1，显示1..24。
实际raw60759371对应原版1936.1.1.12，而旧观察输出11。
仅观察层转换小时，保留raw和原项目时间效果实现不动；hour_convention=game_1_to_24，24不强行进到下一天0时。
新夹具覆盖全部24个小时及非法边界，重启游戏后与原版Start-date日志一致。
初始测试器只检查传输，曾输出accepted=true；语义复核后保留transport-original，并明确标为失败，不能引用其原通过标记。

## 独立核对与隔离

- 验证目标映像/插件/载体实际模块路径在测试host中，保留加载文件哈希。
- 读取原版日志的Start-date，与观察日期对照。
- 开发验证器只读当前映像的国家标签表，核对原生ID38/1确为CHI/GER；不把-start_tag参数本身当证明。
- 该验证器固定当前SHA并检查tag getter机器码，不是Agent的任意内存接口，不提供游戏行动。
- HOI4_AGENT_BRIDGE_READONLY=1在初始化后提前返回，仅安装观察Frame hook，不安装成就、脚本注册、文件/进程重定向、摄像机写入或命令管道。
- root日志改为相对运行目录；独立userdir已实际生成自身日志/设置。未加载正式存档，正式部署二进制哈希未变。
- 游戏资源通过junction共享读取；这是运行目录/userdir隔离，不是OS强制只读文件系统沙箱。

## 复现

先按本仓库README构建。准备全新路径，脚本拒绝已有目录，不删除/覆盖原安装：

```powershell
python tools/prepare_test_host.py --host test/reports/live_run/host --userdata test/reports/live_run/userdata
python test/modules/agent_bridge/run_live_observation.py --host test/reports/live_run/host --report test/reports/live_run/chi --tag CHI
python test/modules/agent_bridge/run_live_observation.py --host test/reports/live_run/host --report test/reports/live_run/ger --tag GER
```

Steam须已运行；启动参数为-gdpr-compliant -nolauncher -start_tag=<TAG> -no-plugin-console。
发现已有游戏时拒绝启动；超时只能请求正常关闭，关闭失败留在原进程，不再开下一局。
报告路径：test/reports/20261025_live_acceptance/，含首次失败、修复后CHI/GER、模块路径、独立标签、原版日志、回归与四角色证据。

## 尚未验收

真实卸载事件、战局身份、读档后正常控制、标签API、多人和多小时稳定性。
原生载入事件与同进程同存档重复载入已完成后续实机验证，见[载入边界](load-boundary.md)。
初始战局的时间行动与有限事件作用域已有后续[实机证据](time-actions.md)，不能据此认为完整战局生命周期完成。后续应继续实机闭环，夹具通过不能代替游戏验收。

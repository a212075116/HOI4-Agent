# 正常取消本国正当化

## 接口

`diplomacy.cancel_justification`，opcode62，原64字节v1请求。parameter为当前公开目标国家ID，secondary必须0；不接受unit、force、州数组或任意脚本。

通过politics.diplomacy.supported_actions发现。模型必须读取当前progress_observation：available=true、catalog_version=1，目标恰好对应一条本国take_state单州活动，尚未达到进度阈值。其他类型、多州、重复/不明活动或不可读状态不回退裸删。

```json
{"operation":"diplomacy.cancel_justification","parameter":25,"secondary":0,"world":2,"action_revision":22,"reason":"取消当前已观察到的本国准备"}
```

示例ID和版本须来自当前观察。CLI也可用`--target 25`，不把目标国家误传为secondary。

## 原生路径与完成含义

复用WarAction/WarWrap，不复制另一套对象所有权。默认sendMode=1的启动行为保持；取消把自有CGenerateWarGoalAction的send字节71设0，force字节70必须仍0，初始构造key341b及默认模式仍先核对。共享工厂消费输入，原版Check和正常队列决定执行，不直接调用内部删除函数或改政治状态。

原版execute1106980的取消分支调用本国政治管理器，按活动key3407与目标删除；本接口先核对真实活动类型、key和唯一性，并拒绝强制外交旁路。单人、暂停、世界/版本/期限与控制上下文检查不变。

成功完成须同时满足本国准备标志false、目标活动消失，而且原始已完成目标集合指纹未改变。达到进度阈值、活动消失但新增完成实例、读取不一致均不当成取消成功。只有completed/OK才有成功completion_scope；拒绝不是已取消。

## 实机验收（2026-10-27）

预告重启后PID9428/world2恢复主线72至1936.12.7.2。真实DEN25州912活动工作量100000/24000000，原版进度416、剩余估计239天。

PlayerSession提交正常取消：回执OK、日期不变、暂停；本国活动1→0、准备标志true→false、已完成实例仍为空。本次政治点16588472前后相同，没有二次收费或返还；这不是对所有类型/模组的通用退款承诺。独立读取确认目标与活动都消失。

取消结果只另存测试槽73，不覆盖主线72。随后按预告恢复72到同一日期（world2→3），独立核对原工作量、进度、政治点及准备标志与测试前一致。当前继续的是仍在准备的主线72，73仅为取消测试分支，下一空槽74。

另测重复取消、取消本国、无活动目标、非零secondary、v2单位别名、旧revision均被原生拒绝，状态不变；CLI目标参数已实际路由到国家输入。恢复后发送旧world的取消请求被WORLD_MISMATCH拒绝，当前活动仍在。

324项Python、21项观察测试通过。42项实际共享构造/取消范围/完成函数体夹具包含21项原有启动回归；另单跑启动构造21项，未将重叠项当成额外唯一覆盖。最终构建通过，0警告0错误（首次全量编译有继承trigger_reg.c比较警告）。
证据：test/reports/20261027_wargoal_cancel/的baseline、cancelled、cancelled-reference、guards-cancelled-branch、restore-main72、old-world-guard及player/session记录。

## 边界

主线恢复由明确的独立存档载入完成，不是代码ROLLBACK.sh退还费用或重建活动。接口不会自动撤销模型的正常取消决定；这里只为开发测试保留了主线。
更广目标类型、多州/阻塞活动取消、自然完成后的目标有效性、到期、宣战及完成时的暂停交接仍未完成。不能用取消成功代替正常宣战链验收。

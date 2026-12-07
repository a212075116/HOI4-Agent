当前扩展契约见[可持续保存空间](campaign-storage.md)：原版保存写暂存后禁止覆盖地发布，槽号上限99999999，目录查询接入模型。以下早期八槽实测记录仍按原时点保留。

# 战局加载与持续会话重新绑定

状态：campaign.load已通过当前模型持续会话与隔离单人CHI实机验收。
本轮加载上轮另一个进程实际保存的Bridge_1私有文件，经哈希一致复制到新host；不是savecheck或固定测试策略替代模型决策。
完整菜单卸载、任意存档/模组/跨版本兼容，以及完整战争/外交玩法仍未验收。

## 语义契约

```json
{"operation":"campaign.load","parameter":1,"secondary":0,"world":1,"action_revision":37,"reason":"Restore the known private campaign slot"}
```

槽为整数1..99999999；旧1..8文件名保留，新槽使用AB八位编号。通过campaign.observe查询，不覆盖旧文件；world/revision来自当前观察，见[保存空间](campaign-storage.md)。
不接收路径、控制台、脚本、内存地址或键鼠操作。secondary必须为0，单人且暂停，未知构建关闭。
缺失槽返回SAVE_NOT_FOUND；错误world、过期revision、超时、重复请求沿用既有拒绝码。
加载失败或超时不得自动重发；可能已经改变游戏状态，只有成功回执允许控制器重新绑定。
同账户测试目录不是防恶意本机进程的安全沙箱；本接口用于桥接自己保存的私有槽，不保证损坏/外部修改存档的安全恢复。

## 生命周期与锁

1. ActionsOnFrame在发布锁内完成身份、版本、上下文及槽校验；保留唯一待加载请求，其他行动不能并发派发。
2. 对选中文件取得只读句柄，拒绝并发写入/删除，检查文件类型和非零长度；完成/失败后释放。
3. 释放g_publishLock后，CampaignLoadOnFrame才调用原版LoadSaveFile，避免加载钩子重新获取同一锁导致死锁。
4. 载入钩子先失效旧观察与普通待处理行动；已接受的唯一加载请求保存在独立状态，不随其丢失。
5. 原版SaveInfo构造/析构和SSO名称所有权不变；通过原版CStartGameCommand及正常队列完成启动，不写就绪位。
6. 等到world恰好增加1、原版控制可用、单人且暂停后，发布新快照并返回completed/OK。
7. 原生读档失败保留LOAD_FAILED；异常世界变化、失败或超时不能被当作加载完成。

加载与启动代码在改变世界前预检，复用ResearchBindings精确构建批准与原版启动绑定校验。
观察位AO_CAMPAIGN_LOAD=65536，其他后续位以observation.h为准；该位必须有AO_ACTIONS。v3布局仍112字节。
行动opcode16，v1布局仍64字节；追加SAVE_NOT_FOUND，旧返回码编号不变。旧客户端必须更新。

## 模型会话的明确重绑定

只有本会话自己的campaign.load收到completed/OK后，才允许同进程session下world增加1。
回执world、暂停状态、加载前后日期、action_revision必须与新观察对应；缺字段或不匹配则停止，不重发。
初始身份保存在initial_identity，当前身份更新到identity，world_transitions记录请求ID、回合、旧新world与时间跳变。
模型收到新的观察事件后，用新world/revision继续决策，旧上下文请求被拒绝。
加载只计一次行动、0模拟小时；恢复旧日期不退还已消耗预算。自然推进小时累计，不按最终日期减初始日期计算。
非加载行动遇到任何世界变化仍立即停止；不把一般世界变化悄悄解释为合法恢复。

## 实机证据 → 结论 → 下一条路径

目录：test/reports/20261025_campaign_load/；未设置诊断环境标志。

| 证据 | 观察 | 限定结论 |
|---|---|---|
| source-save.json | 源于上轮PID90388的30827112字节文件，SHA ac8caa59a7bd6c115c9da370c3cea640d3dc2fd35619f98032023e503285ea4b；原件/副本一致 | 同构建、经验证复制的既有私有保存文件 |
| model-load/state-0002.json、before-load-reference.json | 新局PID73868选择construction1，运行24小时：日期60759395、工作量220000 | 明确不同于保存内容 |
| receipt-0003.json、restored-reference.json | 加载完成，world1→2，日期60759395→60759371，恢复basic_machine_tools、工作量110000及空槽储存科研100000 | 实际恢复上轮Bridge_1，不是仅文件头检查 |
| model-load/ | 同一个控制会话继续为槽1选择construction1，并再运行24小时，两项工作量220000 | 5次模型决策均OK；累计48小时，最后暂停；未重启控制器 |
| verification-live.json | 独立读取匹配；旧world请求WORLD_MISMATCH，缺失槽SAVE_NOT_FOUND；源文件和副本哈希未变 | 拒绝请求不切换世界；保存未被加载改写 |
| load-fixture/result.json | 实际请求源码18项检查通过，模拟引擎 | 包含锁外加载、文件固定、并发行动阻止、失败保持失效；不替代实机 |

live-final/live.json记录实际DLL哈希与正常关闭exit=0。首个只观察进程为最终失败发布保护修正正常关闭，不计为加载验收。

## 后续范围

本轮证实了有限的跨进程保存文件恢复：保存来自前一测试进程，当前进程经私有副本实际加载。
不据此声称进程无缝迁移、跨构建兼容、任意模组兼容、完整菜单卸载或所有游戏状态字段已经验收。
保存/加载这条已验证路径先保持稳定；下一步优先扩展正常军事/战争可见状态与行动，推动实际玩家能力，而非继续重复证明同一读档路径。

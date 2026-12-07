# 普通军事通行权请求

## 使用与范围

单人、批准构建、已暂停、当前国家的正常外交请求；不强制 AI 接受，不修改回复或通行权内存。
父模型通过结构化 `politics.observe` 选择目标，再提交 `diplomacy.request_military_access`。
这不是完整外交系统，不包括提供/撤销通行权、舰队停靠权、联盟或宣战。

```json
{"operation":"diplomacy.request_military_access","parameter":16,"secondary":0,"world":2,"action_revision":123,"reason":"根据当前公开好感申请正常军事合作"}
```

示例 ID、战局和版本必须换成当前观察值；不接收脚本、内存地址、控制台文本或 unit。
目标必须来自完整且当前有效的外交目录，满足原版命令检查。

## 能力发现

共享 v3 的 32 位能力标志已满；此方法不新增、复用或溢出标志位。
使用 `politics.diplomacy.capability_catalog_version=1` 和 `supported_actions`。
目录没有该方法（含旧 DLL）、版本未知或上下文变化时，客户端在发送 opcode 35 前拒绝。
查询不会自动更新旧决策令牌；父模型必须重新观察并重新决策。
快照旧版 `actions.allowed` 仍只列其位图方法；此方法从上述版本化目录发现。

## 状态与完成语义

`military_access.targets`：country_id、available、explicit_access、can_request。
explicit_access 仅表示原版显式军事通行权，不等价于所有阵营、战争或路线通行规则。
不可读与无权限分开表示。所有当前存在目标均检查，当前上限 512 个国家对象。

行动回执 `completion_scope=original_request_processed_not_permission_granted`：
只说明原版执行器已实际处理请求，不能据此移动部队穿越目标国。
`latest_request` 提供当前世界最近一次本国请求：

| outcome | 含义 |
|---|---|
| enqueued | 进入正常命令队列，尚未观察到原版处理 |
| pending | 已观察到请求处理，尚未收到原版回复 |
| rejected | 原版回复 result_mode=1 |
| accepted | 原版回复 result_mode=2，且显式权限独立可读为真 |
| accepted_reply_permission_pending | 收到接受回复，但权限尚未确认 |
| access_observed_reply_unobserved | 权限存在，但本轮没有跟踪到接受回复 |
| conflicting_native_replies | 同一跟踪请求出现矛盾回复，不能推断正常完成 |

跟踪仅限当前世界单个最近请求；不暴露其他国家无关外交，不调用 AI 评分器。
待回复期间保守禁止再发请求。30 天过期/撤回尚未接入，不能将无回复自动判拒绝。
读档/换世界会清空跟踪，不把恢复前回执套到新世界；原版保存的权限可独立观察。

## 实机证据

`test/reports/20261027_military_access/`：
- baseline-politics.json / baseline-request.txt：旧 DLL 无方法目录，客户端拒绝。
- modified-politics.json：新 DLL 实际加载后目录可用，恢复槽 41 不计模拟推进。
- player/：父模型依据意大利公开好感 +16 及原版资格发请求，初始 pending、权限 false。
- wait/：自然推进 1 小时后原版回复 mode=2；权限 true，停止等待并保存新槽 42。
- independent-final.json：独立只读字段解码与全部 88 个目标权限一致。
- dispatch.json / ledger-result.json：实际 C 分派和 C++ 回复记录函数的合成回归，不冒充实机。
- ownership2/result.json：共享原版构造器/工厂所有权 23 项合成检查。

原版动作 key=0x2934，构造器 0x10fa9e0；共同工厂 0x1102da0 消费输入对象。
原版执行器 0x1103030 的旁路观察器只复制本请求事件，原函数仍调用一次。
绑定检查包含批准构建、RTTI、函数文件/加载字节、构造器调用见证；未知构建关闭。
本轮真实拒绝、30 天超时、跨进程恢复槽 42、复杂战争/国家消失尚未验收。
多人禁用；GUI 连续刷新与完整非视觉玩家能力未由本轮证明。

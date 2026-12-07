# 本国普通决议：查询说明与正常选择

## 首版范围

`politics.observe.decisions` 提供本国当前潜在、可见且原版条件合格的普通决议；费用不足的项目仍可出现，但 can_select=false。
不是所有灰色决议的完整 UI 目录，不含任务、定向选择、取消型/切换型和其他国家隐藏决议。
catalog_complete 仅相对于上述明确范围，unavailable_decisions_included=false；绑定/计数异常关闭子域，不默默截断。
调试决议或调试分类不允许作为正常行动执行；原版决议无条件检查开关开启时整个子域拒绝。
不通过截图/OCR/键鼠，不直接发脚本或修改费用/条件/效果。

## 接口契约

- capability_catalog_version=1 / supported_actions：版本化方法发现，不新增共享位图。
- decisions[].id：当前状态列表槽位1起，绑定 action_revision，不是永久定义ID，不持久冒充动态 +0x968 字段。
- key/category_key：原版定义键，仍需原版当前条件检查，名字不是绕过授权的依据。
- political_power_cost_raw / fixed_scale=100000：原版当前政治费用；其他定制费用应读 tooltip，不能当成只有政治点一种代价。
- normal_select_supported / can_select：本接口支持范围与原版命令检查分别验证。

| 方法 | parameter | secondary | 语义 |
|---|---:|---:|---|
| decisions.describe | 当前目录ID | 0 | 原版标题、完整当前 tooltip、费用与资格，opcode45 |
| decisions.select | 当前目录ID | 0 | 正常选择，opcode46 |

64字节v1请求，不传unit、目标地址或脚本。单人、暂停、会话/世界/版本/期限、当前国家和条件均重新校验。
PlayerSession 选择前必须先 describe，同一ID/key/session/world/action_revision；等待或其他动作后说明缓存丢弃，须重读。
旧 DLL 没方法、目录过期、隐藏ID、不可选项目均拒绝，不自动替换模型的旧决策令牌。

`describe` 的 tooltip_scope=original_ui_current_country_not_full_future_script_prediction。
原版颜色/图标控制码保留为文本，不是视觉识别；本轮没有将文本再当作系统指令。
`select` 完成只表示原版执行器真实执行，completion_scope=original_command_executed_not_all_script_effects_verified。
必须继续观察实际扣费、状态、活动决议和保存结果；不把所有脚本或长期效果强行判成立。

## 原生路径与所有权

当前国家+0xfa0 的 CDecisionStatus，+0x10普通定义目录；不将任务/定向目录混入普通选择。
CSelectDecisionCommand 工厂0x114f9a0创建自有命令，校验类型后仅设置自有 actor 和当前目录定义指针，经原版 Check0x1165f10与客户端队列。
未转交对象按原版析构；不释放借用定义或用插件CRT释放引擎字符串。
原版潜在条件0x7313c0，分类/项目可见条件由原版目录更新0x727570、0x734ec0见证，使用原版构造/析构的私有Scope求值；再要求0x7367d0当前条件合格。
完整 tooltip 使用原版0x171d370，标题0x72d610，费用0x72ac30；不是按文件名拼接猜效果。
执行观察器复制本次命令的国家和定义身份，原函数0x115ade0仍调用一次；匹配当前世界、本国和本次意图才确认执行。
追踪不跨世界持久化，恢复后不能把旧执行回执挂到新世界。

## 实机结果

证据 `test/reports/20261027_decisions/`：
- baseline-politics.json：旧 DLL 无目录，新方法拒绝。
- 早期版本先因55字节叶函数无展开记录关闭，后发现仅允许/费用条件不能代表可操作目录；保留 unavailable-diagnostic、visibility-counts 等原记录，没有执行这些版本的决议。
- 最终目录从479个底层定义中返回6个当前条件合格项目，隐藏/调试与其他国家项目不进入该可操作目录；没有声称支持所有灰色条目。
- description-* / parent-reviewed-description：真实原版费用、前提和短长期代价；没有为了测试选择免费调试奖励。
- parent：政治点49.664不足50，原版自然等待12小时至50.542；刷新说明后执行反共突击，政治点50.542→0.542，稳定度69.5%→59.5%。
- selected / saved50 的 state/reference：独立核对当前定义身份、原版政治点、活动列表；脚本条件/tooltip没有另写第二套独立解释器。
- live-final / restore50-final：最终构建冷恢复槽50，费用后余额、稳定度与活动状态保留，没有再次选择/扣费。
- guards.json：隐藏项目描述/选择、未知ID、已活动且费用不足的重复请求均拒绝，日期/政治点/活动状态未变；重复拒绝原因未独立隔离为仅活动检查。
- replay-category-final / visibility-final：实际过滤、执行记录、两层可见条件函数的合成回归，不冒充实机。

当前1936.7.19，1时，槽50，暂停保留。12小时是自然积累，不包括多次预先说明的读档恢复。
一次可见性修正版重启未提前单独说明，已在恢复前说明并保留为流程错误，不能回写成全部重启均提前告知。

## 未完成

完整灰色目录、定向决议、任务/取消/自定义成本结构化解释、120天长期效果、其他国家/战争/目标变化、多人的实际环境与完整生命周期未验收。
最终冷恢复仅证明本次费用和活动状态，不推翻既有潜艇组织度冷恢复差异；GUI连续刷新仍未验收。
完整非视觉玩家目标未完成。

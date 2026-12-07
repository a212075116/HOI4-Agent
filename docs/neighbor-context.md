# 邻接、归属与空地目的地（初始单人实机通过）

## 当前事实

当前源码扩展military.observe，提供movement_options；原生结构化决策可据此选择无本国师驻扎的友方邻省。
原版单师战略转移到已驻军省份的既有验收仍有效；新空地目标有本轮单独实机证据。
优化版已用PID89936实测空地邻省移动并独立核对，metadata的unoccupied_neighbor_arrival_live_verified=true。

## 结构化契约

军事JSON新增military_context_version=2。
每个已有本国师所在省份选一个代表师，枚举一跳邻接并输出：
unit、from、target、owner、controller、edge_kind、occupied_by_own_unit、legal_redeploy。
这是公开地图归属与本国部队位置，不输出敌军位置、数量或隐蔽情报。
最多128项，movement_options_complete明确指出是否截断；不声称已枚举全部省份或所有部队行动。
legal_redeploy仅在代表师空闲、邻接原生类型0、目标本国拥有且控制、原版validate-only路径检查通过时为true。
其他类型只是当前未支持，不能把false解释成该连接在原版绝对不可通行。
候选由临时原生命令校验，随后按原生所有权释放；查询不入队移动。
请求执行时重新核对师身份、空闲状态、邻接、归属及原版检查，不信任客户端候选布尔值。
原来“另一个本国师所在位置”的已验收目标路径保留。

## 二进制来源

只适配现有批准SHA；未知版本关闭。
原生省份getter叶函数RVA0x1ca1b0（31字节）证明GameState+0x2b0为省份表、+0x2bc为数量。
同时验证GameState+8虚表及getter入口，省份对象须匹配CProvince RTTI。
原生RVA0xe7e270证明：CProvince+0xb8为地图数据，+0x70为邻接数组、+0x7c为数量；
每项0x30字节，+8为目标省份ID、+0x10为连接类型。不是从地图图片计算出来的邻接。
RVA0xe796b0证明省份关联CState+0xc8归属字段；控制方使用已见证的省份+0x188。
原生完整函数/叶片段与加载映像比较，CState/CProvince类型和数组边界逐项检查。
地图邻接与归属进入军事signature，避免观察到归属改变却不更新行动版本。

## 已观察到的实机证据

初版PID59936实际返回128个候选。独立只读参考逐项核对邻接、归属、类型、
本国驻军占用状态，并记录反向邻接；128项全部一致。
9843的候选例子：11761已有本国师；11822归属/控制48（不是本国38），拒绝；
6904归属/控制38、类型0、无本国师驻扎、原版路径检查通过。
模型选择6904，命令completed/OK，原生路径建立；重复下令拒绝。
但六小时推进仅完成一小时即TIMEOUT，**未验收到达且路径清空**，本轮初版测试accepted=false。

## 性能纠正与运行阻碍（历史记录保留）

初版在每个邻接对象和候选中重复ResearchBindings/完整代码验证，放大了每帧成本。
已将绑定校验提升为每次上下文读取/操作校验一次；循环仍保留对象类型、数组、身份和归属验证。
优化版已构建、映射适配夹具通过，并在新独立进程中实际加载完成复测，见下节。
旧测试进程正常关闭窗口后未在60秒内退出；仅请求WM_CLOSE及确认归属线程的WM_QUIT，未强杀。
现有游戏进程保护正确拒绝再启动第二局；曾询问是否允许仅结束该私有进程，但未获授权时没有强杀。
旧PID59936随后自行退出，已由进程缺失和新启动保护通过确认；其最终退出码未知，不能补记为0。
原授权问题已无需处理；新PID89936正常关闭退出0。

## 优化版实际验收

新PID89936实际加载的DLL哈希与现有build/Release一致。
模型根据128项已独立核对的候选选择：师000006a400000033，9843 →6904；
目标拥有方/控制方均38、原生类型0、没有本国师驻扎，原版合法性检查通过。
下令completed/OK；两次各6小时自然推进均OK：raw60759371 →60759377 →60759383。
包含五领域再观察在内，两次步进分别13249ms与12827ms，未触发119s超时。
最终省份6904、destination=0，反向省份驻军核对一致，游戏暂停。
重复移动、空地外国邻省与未知师ID拒绝，不推进时间。
新游戏正常关闭退出0；未使用视觉、直接位置写入、控制台、资源赠送或强制结束进程。

独立夹具对比见[诊断与性能证据](shutdown-performance.md)，不能把单次夹具耗时比当作全游戏性能比。

## 复测入口与证据

旧进程退出后，以现有build/Release优化版启动新私有报告目录，再运行：
`test/modules/agent_bridge/verify_movement_actions.py --host HOST --pid PID --unoccupied-neighbor --output FRESH`
该模式要求context_version=2、无本国占用且原版合法，独立核对全部候选，再仅下令一次，
按六小时步进，直至到达且destination=0；总预算96小时，不能把中间省份切换当作完成。

test/reports/20261025_neighbors保存query.json、independent-neighbor-reference.json、
verified-actions/result.json（初版失败）、verified-efficient/result.json（优化版通过）、
live-efficient/live.json及build-bounded-validation.log；旧退出请求和失败记录保留。
完整自主策略循环、外交/战争和完整生命周期仍未完成。

当前每项附带可用性限定的[公开省份信息](public-province-context.md)，旧邻接、驻军、行动资格和截断字段不变；海区等不支持条目不会伪造为陆地事实。

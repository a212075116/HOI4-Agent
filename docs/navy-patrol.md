# 本国海军观察与正常巡逻

## 玩家路径与当前范围

`military.observe.navy` 提供本国舰队，以及其中本国所有且控制的特遣舰队和成员舰船。
本轮接通舰队海域添加、单个特遣舰队待命/巡逻请求；不读取敌方隐藏舰队，不赠送舰船、燃油或战果。
仅批准构建、单人、有效世界与版本、已暂停的正常控制上下文；不回退视觉或控制台作弊。

## 观察

- fleets[].id/name：完整舰队身份与原版名称，不是特遣舰队 ID。
- regions：舰队共享作战区域列表；设置它会影响该舰队的所有编队，不能描述成单个编队私有区域。
- all_members_owned_controlled：整舰队区域修改的额外范围检查；有非本国所有/控制成员时不允许修改。
- task_forces[].id：完整 64 位身份，不硬编码低位类型标记；新建对象的标记可能不同。
- province/destination：原版当前位置及当前路径末点；不是瞬移或完成航程的预测。
- mission_type：原版当前类型。接口允许请求 0=无任务/待命、1=巡逻；其他现有类型保留原始数值，不猜名称。
- can_request_hold/can_request_patrol：本接口范围与原版命令检查；不保证抵达、出击或打赢。
- ships[].id/type_key：成员舰船身份和原版类别键，如 light_cruiser、battleship、submarine；不是舰名或完整设计。

舰体/组织度已有[后续观察与待命证据](navy-condition.md)；母港与正常返航已有[后续接口](navy-home-return.md)，燃油、维修仍未绑定，当前省份不能冒充母港。
本轮实际读取 3 个舰队、6 个特遣舰队、46 艘舰船。计数/对象/来源/父子关系不符关闭子域，不悄悄截断。

## 语义接口

从 navy.capability_catalog_version=1 / supported_actions 发现，不添加已满的共享位图标志。
所有方法使用 72 字节 v2、parameter=0、unit=完整 ID。单人/暂停/世界/版本/期限及原版上下文再次校验。

| 方法 | unit 的身份 | secondary | 完成语义 |
|---|---|---:|---|
| navy.fleet_region_options | 舰队 | 0 | 公开区域名称、海域、与成员位置邻接关系及原版添加检查，opcode 43 |
| navy.add_fleet_region | 舰队 | 新区域 ID | 保留原列表并添加一个区域，实际完整集合一致才完成，opcode 41 |
| navy.set_mission | 特遣舰队 | 0 或 1 | 观察到原版任务类型符合请求才完成，opcode 42 |

区域选项作为 PlayerSession 的零游戏小时步骤进入 navy_region_options，含会话/世界/action_revision。
添加区域必须来自当前同一舰队的完整选项；执行其他动作后缓存丢弃，重选需再查询。
严格区分两类 ID；把舰队 ID 当特遣舰队，或反过来，均拒绝，不对该 ID 直接调用函数。
旧 DLL 没有方法、未知目录版本、过期选项和非法参数均拒绝，不自动更新旧决策令牌。

## 原生路径与防误用

CCountry 的舰队数组由 0x6cf6c0 的 +0x278 getter 见证确认；父子关系、国家所有/控制和 RTTI 逐项核对。
CNavalMissionSetRegionsCommand 构造器 0x1346fa0 接舰队和区域数组；Check 0x1358a70 进入原版海域检查。
原版检查对无效区域可能解引用空对象，因此桥接先验证全局索引、对象、ID 与正海域面积，再允许调用。
新命令是原区域与目标的并集，不把现有区域替换成单一目标；按集合验证，允许原版调整顺序。
CNavalMissionSetTypeCommand 单编队构造器 0x1347990，经 Check 0x1358b30 和正常客户端队列；原版图标表 0xfb6710 确认类型 1 对应 patrol。
构造后验证命令只含目标 CRef 和正确参数；未转交的自有对象才析构，不改游戏对象字段。
0 型待命沿用原版处理，不承诺即时停止舰船或自动返回指定母港；巡逻阶段未测待命；后续待命执行已在[舰况阶段](navy-condition.md)实测，不代表返港。

区域检查主要确认原版允许的海域，不等于精确航程、封锁通行、危险程度或巡逻效率。
邻接关系来自公开地图，只表示与某个舰队成员当前位置邻接；不保证与每个成员都邻接。

## 实机证据

`test/reports/20261027_navy/`：
- baseline-military.json / baseline-action.txt：旧 DLL 无 navy 子域，客户端拒绝新方法。
- restore44.json：预先说明后恢复 1936.7.16，20 时；不算模拟推进。
- options.json / independent-public-regions.json：304 个名称和海域标记独立一致。
- player/：父模型选择给 Kriegsmarine 添加 Danish Belts（207），仅对两艘轻巡洋舰编队下达巡逻。
- before、region-added、patrol-requested、hour1、hour2、saved45 的 state/reference：全量舰队/编队/舰船字段独立核对。
- 第 2 个自然小时位置 6389→2408，独立确认 2408 位于区域 207 且没有州对象；后续航点 2431。
- guards.json：两类身份混用和陆地区域均被原生拒绝，日期和海军观察不变。
- replay/result.json、python-tests.json、observation/result.json：资格/协议及客户端回归，不冒充实战。

已保存新槽 45，时间 1936.7.16，22 时；当前暂停，巡逻部署保留。未覆盖真实海战/侦察结果、母港/舰体状态、精确范围/燃油、海军战斗中断、撤离/维修/编队重组、真实多人、槽 45 冷恢复、完整生命周期与 GUI 连续刷新。
完整非视觉玩家目标未完成；任务类型成功不等于巡逻搜索完成或取得海战战果。

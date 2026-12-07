# 只读观察协议 v2（历史）

当前端点已升级[观察v3与时间操作](time-actions.md)；以下布局、不可用声明和测试数仅属于v2历史版本，不代表当前源码。

历史状态：代码/夹具/构建通过，CHI和GER隔离单人新游戏基础实机验收通过；范围见[实机记录](live-acceptance.md)。
M1尚未完成：真实战局身份与卸载仍缺；隔离部署和重复载入已实机验证，国家标签文本仍未读取。

## 端点与边界

- 宿主启动前显式设置`HOI4_AGENT_BRIDGE_READONLY=1`才启用，默认关闭；不支持运行时卸载/热重配。
- 共享区`Local\HOI4-Agent-Bridge-observation-v2-<PID>`；payload88字节，共享区96字节。
- 仅当前用户读取；发布器用创建句柄写入；仅支持Windows x64。不是同账户高权限攻击者防篡改机制。
- 复用既有Frame入口的指定线程，每200ms最多一次；奇偶序列锁提交，客户端重试最多8次、拒绝超过2秒的快照。
- v2有独立名称与版本，v1客户端拒绝v2，不解析错位结构。
- 不使用视觉输入、控制台文本、键鼠或原始地址操作，不接受任何游戏行动。

## JSON字段

| 字段 | 含义 |
|---|---|
| `session.id` | PID/进程创建时间形成的发布器身份，不是战局身份 |
| `state_revision` | 发布序号，`revision_scope=publication`，不是动作并发令牌 |
| `state.date` | 绑定/模式/世界检查通过的日期；hour按原版1..24，hour_convention明确标注；失败为null |
| `state.player_country` | getter见证通过时输出`id`及`id_kind=native_country_tag`；失败为null |
| `player_country.tag` | 当前为null；不把整数当作三字母标签或国家数组索引 |
| `capabilities.world_session` | 不可用，`WORLD_LIFECYCLE_UNVERIFIED` |
| `capabilities.actions` | 不可用，`READ_ONLY_ENDPOINT` |
| `capabilities.native_groups` | 插件绑定组就绪状态，不代表模型获得这些组的操作权限 |

`ok=true`只表示协议快照有效；可能仅日期可用、国家不可用。拒绝过期、撕裂、身份不符、未知协议和矛盾能力标记。
模式判定仍复用网络对象谓词，只读调用，不改权限；多人不发布日期/国家。

## 国家读取

详见[国家绑定证据](player-country-binding.md)。RTTI槽自动定位getter，异常展开信息合并连续分片，核对整个函数的文件/加载字节。
从返回段提取GS根及主/备用字段，再与批准的既有字段资料交叉核对。
只读复现`primary>0 ? primary : fallback`，不执行getter本身，也不触发其断言/TLS路径。
检查当前对象确为CInGameIdler，检查槽、对象、GS和两字段稳定；发布前再核对一次国家ID与日期/GS。
国家失败独立于日期：日期可以继续可用，国家返回绑定缺失、getter变化、非游戏内对象、世界缺失、不可读、无国家或不一致原因。
首次实机发现继承GameDate解码小时为0..23，比原版日志少1；仅在观察层转换为1..24，保留raw，不改变原项目/旧效果的时间运算。
当前依赖core/diag/var64的既有资料；不额外写死RVA，不自动批准其他映像。字段归属后续可再解耦，当前明确显示依赖失败。

## 生命周期未完成项

进程存活和新鲜度不能证明当前仍是同一存档；GS指针复用、同日期重载已有实际载入事件，但尚未输出独立战局身份。
当前不产生战局ID，不把最新发布序号当作真实世界版本，尚不允许游戏行动。
旧观察可能在卸载后新鲜度窗口内仍可读；任何未来行动都必须先接通真实生命周期，而非依赖2秒过期判断。

## 本仓库测试

```powershell
python test/modules/agent_bridge/run_observation_tests.py
python test/modules/agent_bridge/run_player_country_tests.py --image "D:/SteamLibrary/steamapps/common/Hearts of Iron IV/hoi4.exe" --output test/reports/player_country
```

第一条仅编译/运行合成发布器与IPC。第二条只映射当前已知PE的字节和合成GS，实际getter机器码不执行。
原生观察78检查、默认关闭26检查（含小时边界）、Python9测试通过；国家/生命周期适配层检查扩展为31项与原生符号目录36检查通过。
fixture日期/国家数字仍为合成；CHI/GER实机结果独立记录，不与fixture混记。
承载DLL仍含继承代码；只读启动分支已经跳过legacy功能，安装观察Frame与载入/析构保护；析构真实路径仍未验证。正式游戏目录现用插件未替换。

载入失效原因、诊断开关及实机通过/失败记录见[生命周期证据](load-boundary.md)。

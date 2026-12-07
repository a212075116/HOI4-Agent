当前扩展契约见[可持续保存空间](campaign-storage.md)：原版保存写暂存后禁止覆盖地发布，槽号上限99999999，目录查询接入模型。以下早期八槽实测记录仍按原时点保留。

# 战局保存：campaign.save

状态：已通过隔离单人CHI实机、当前模型持续会话及独立读取核对。
保存及[campaign.load/会话重绑定](campaign-load.md)已实测；同构建私有副本跨进程恢复已通过，广泛兼容和完整卸载仍未完成。

## 模型契约

```json
{"operation":"campaign.save","parameter":1,"secondary":0,"world":1,"action_revision":9,"reason":"Save a meaningful paused campaign to unused private slot1"}
```

- parameter为整数槽1..99999999，secondary必须为0。具体world/revision取当前观察，示例不是固定上下文。
- 旧1..8映射为Bridge_N.hoi4，新9..99999999映射为AB八位编号.hoi4；通过目录查询选空闲槽，模型不能提供路径、文件名或脚本。
- 观察capabilities.campaign.save_available与actions.allowed声明支持；load_available单独声明加载能力，见加载文档。
- 只在经批准构建、单人当前世界、暂停状态及私有测试host/userdir启用。
- session/world/action_revision/deadline/请求ID沿用原生行动协议，预算计一次行动、0游戏小时。
- 既有槽返回SAVE_EXISTS，不提供覆盖、删除或自动轮换功能；停止后由模型决定如何处理。
- 成功需原版暂存保存返回真，确认非空普通文件，并禁止覆盖地发布到最终名称；回复completed/OK。
- 原生调用失败或文件确认失败返回NATIVE_FAILED，可能已有部分文件，不能据此推断完全无副作用；不得自动重发。

## 原生实现与所有权

原版savegame路径0x280d0d构造SaveInfo，名称放在+0x20，app虚表槽110取得loader，调用0xda3530(loader,info,0)。
GUI保存回调0x1dea350独立印证相同调用顺序；0xda3530返回AL，并转入正常本地/云保存路径。
本实现限定默认本地SaveInfo：+0x55为0；名称用原生构造后的空SSO字符串，不分配跨边界内存。
SaveInfo用原版0xbc0880构造，0xbc0960在finally清理；保存调用、两条内部路径、ctor/dtor及getter与当前磁盘/加载代码核对。
精确构建SHA由已有ResearchBindings批准；未知构建关闭能力。第三方MinHook未修改。
保存仅在指定游戏线程执行；不调用savecheck、LoadSaveFile或StartGame，不改变world身份。
保存期间共享区可能短暂过期；操作完成后重新发布，客户端只等回执、不重发保存。

## 协议变化

保持v3布局112字节，增加AO_CAMPAIGN_SAVE=32768；保存加入时有效flags范围为65535；后续加载位65536及目录查询位1048576另行加入；完整位定义以observation.h为准。
该位必须同时有AO_ACTIONS；不满足关系的快照拒绝。旧客户端遇到新位会拒绝，应配套更新tools/observe.py。
行动v1布局仍为64字节，opcode15；追加返回码SAVE_EXISTS，不改变旧返回码编号。
持续player_session支持此零小时行动，加载重绑定也已接入，恢复日期不退还预算。

## 实机证据 → 结论 → 下一条路径

目录：test/reports/20261025_campaign_save/。

| 证据 | 观察 | 结论 / 限定 |
|---|---|---|
| model-save-live/ | 当前模型3次决策：选basic_machine_tools、保存槽1、自然推进24小时，均completed/OK | 不是只写了离线脚本 |
| state-0001/0002.json | 保存前后日期60759371、world1、科研110000及其他观察一致 | 独立保存不附带读档 |
| save-file.json | 30827112字节，HOI4bin头，SHA256记录 | 真实文件生成；内容可恢复性仍须加载验收 |
| verification-live.json | 一天后科研220000、日期60759395，独立读取匹配；文件哈希不变 | 游戏继续模拟，保存文件不被随后运行改写 |
| verification-live.json | 覆盖SAVE_EXISTS；非法槽BAD_REQUEST、错误world WORLD_MISMATCH、旧revision REVISION_MISMATCH、超时EXPIRED | 被拒请求未生成槽2文件 |
| save-fixture-fixed/ | 实际请求处理源码10项检查通过，游戏保存调用为模拟 | 包括多人拒绝；不是多人实机验收 |

初次回放多人用例因切模式未刷新revision而先命中REVISION_MISMATCH，记录为失败；用当前版本快照复测通过。
初次观察测试把65535当未知位，与新合法位冲突；改用65536测试未知位并补新能力关系测试，保留旧失败报告。
最初未分配交互stdin的模型会话立即EOF，0行动、安全暂停；之后新会话仍连接同一个游戏，不重发任何行动。

## 后续范围

[campaign.load](campaign-load.md)已实际恢复本轮Bridge_1文件，并核对科研和日期、继续正常模型行动。
此后不再把文件大小/bin头当作加载证据；完整菜单卸载、损坏存档恢复和广泛跨版本/模组兼容仍未验收。

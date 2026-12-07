# 本国陆军师的结构化观察

1.19.4.2 的 `war_context.capitulation` 已接入原版 `has_capitulated` 标志；可用时提供真实布尔值，不可用时不猜测。它不是通用战局结束或胜利判断，见[新版地图与补给](version-1194-map-logistics.md)。

## 已有能力与调用

`tools/act.py --host HOST --pid PID military.observe` 返回当前国家陆军师的结构化身份与所在省份。
每项提供引擎对象ID（16位十六进制字符串，不是内存地址）、province与destination；后续新增的可选[战备比例/参战状态](military-readiness.md)已分别验收。
当前查询只允许批准构建、有效战局、原生当前国家、单人私有测试host。
`tools/episode.py` 的综合观察现同时包含military；暂停且前后行动版本一致才交给模型。
军队实体不能用数组下标或内存地址作为后续操作身份；ID仍必须绑定进程和世界incarnation。

移动扩展见[原版战略转移](movement-actions.md)。仅在验证绑定与控制就绪时开放military.redeploy；没有teleport/delete或任意军事命令接口。

## 原生来源与可见性

只遍历原生当前国家对象的陆军列表，不遍历全世界军队数据库。
在批准SHA下验证唯一RTTI：CCountry、CArmy、CProvince，且每项两个国家归属字段均等于当前国家。
此保守范围排除本轮发现的另一个含13个外国师的列表，不把它当作本国可控部队。
不输出敌军、隐蔽情报、原始指针或未经验证的字段；原版兵力条/组织度比例现有独立证据，人数、补给与缺装仍未验证。

原生函数RVA 0x6d95e0的完整加载代码验证，并校验文件见证：
- 0x6d95f5：CCountry +0x29c 列表数量。
- 0x6d9610：CCountry +0x290 师指针列表。
- 同函数由列表项目读取 +0x1f0 的当前省份对象。
当前位置使用原生+0x1f0关联CProvince +0xa4，类型和范围均校验。
移动实测发现+0x28数值不会同步更新，不再用它判定当前位置；此前静止局的一致性不足以证明运动时一致。
师ID使用原生可序列化引用的8字节身份；重复ID拒绝整次查询。
代码仅以已批准PE为字段依据，不声称这些常数可自动兼容下一版本。

## 实机验收（2026-10-25）

隔离启动参数含-start_tag=CHI，未覆盖原插件部署、未启用作弊或视觉链路。
最终修改版PID92288：57个本国陆军师，首项ID000006a400000033，省份9843。
独立参考逐项读取，并反向遍历每个省份的驻军列表验证该师确实在其中；57项完全一致。
模型获取五领域状态后，只选择合法的一小时自然推进；回执completed/OK：
raw60759371 →60759372，最终暂停；独立参考再核对全部57项。
这验证了军事状态可进入模型交接，不等于已经发出军事命令或证明战争策略。

实际测试发现一次版本发布顺序错误：新增军事flag在比较快照flags之后才加入，
导致暂停期间每次查询也递增action_revision，综合观察拒绝OBSERVATION_CONTEXT_CHANGED。
已将军事flag/signature发布移到快照比较之前；保留诊断记录，新增暂停版本稳定回归，
最终重启实测五领域捕获、一小时行动和再次捕获全部通过。没有降低一致性检查绕过错误。
初次构建中漏声明signature造成编译失败，也保留原日志；修正后构建成功。

证据：test/reports/20261025_military 下的model-state.json、model-decision.json、
model-result.json、final-reference.json、capture-context-diagnostic.json及live-revision/live.json。

## 扩展状态

原版嵌套行动的正常战略转移已进入实机验证，见[移动接口](movement-actions.md)。
原版外层check槽9委托到内部槽10，外层execute槽10委托到内部槽9；两层不能套用同一槽语义。
外交、战争操作、可替换模型后端、完整生命周期等目标仍未完成。

后续战备扩展及当前模型根据组织度变化决定休整的实测，见[战备比例](military-readiness.md)；上文初期一小时回合是历史验收，不覆盖本次新增字段。

后续[每师物流观察](unit-logistics.md)已补当前装备、完整模板需求/缺口和原版单位补给状态。全局supply字段仍表示完整网络未覆盖，不能与每师状态混淆。

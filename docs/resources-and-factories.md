# 本国资源分配与民工去向

## 使用与边界

资源上下文嵌入现有production.observe，民工分配嵌入construction.observe；不新增任意地址或控制台输入。
仅提供当前玩家国家的正常可见经济数据，未知构建/类型/范围关闭对应字段，不猜测余额。
本轮接通观察和已有正常生产分配；后续[新建进口合同](trade-imports.md)已接通；调整和取消见[合同管理](trade-contracts.md)。

## 民工分配

factory_allocation包含effective_total、construction、unallocated和五类原生消费者的实际分配：
consumer_goods、special_projects、licensed_production、trade_imports、contract_payments。
各项是整数工厂数，不是工作量、百分比或法律模板的静态目标值。
校验effective_total=construction+unallocated+五类消费者总和，并与原生消费者合计一致。

本轮GER槽25为39=2施工+37消费品+0未分配，其他四类为0。
因此“仅2座可施工”不是“37座都拿去进口”；排队后这2座已经分配，不能又当作2座闲置重复使用。
37的完整国家修正构成尚未重建，consumer_goods_modifier_breakdown_complete=false；不能仅用35%法律模板硬推实际分配。

## 国家资源池

resources.available=true时fixed_scale=100000，entries逐资源提供：
- produced_raw：原生produced池。
- imported_raw：原生imported池。
- reserved_for_export_raw：原生to_export池，待出口额度而非已经成交。
- exported_raw：原生exported池，实际出口记录。

例如本场景煤produced=235、待出口117.5，但实际exported=8；进口为0。
不得把117.5直接当作卖出量，或在实际资源分配中重复扣减待出口与已出口。
资源名称来自原生词法表，包含本构建的coal，不硬编码“永远只有六种资源”。
尚未合并宗主/附属转移、其他消费/配送和全部资源修正，所以balance_complete=false。
不把这四列简单相减称为完整“可用余额”；实际制造供给以下面的生产线分配为准。
trade_actions_available按原生贸易绑定状态报告；具体创建范围见[正常进口](trade-imports.md)，不等于完整贸易操作。

## 生产线资源

lines[].resource_allocation提供固定尺度、原生output_factor_adjustment_raw及逐资源：
supplied_raw、shortfall_raw、required_raw=supplied+shortfall。
空none引用只能在供给/缺口均0时忽略，遇到未知类型、重复资源或越界则关闭该字段。
当前缺口与当前惩罚不是相同比例，也不承诺资源恢复时惩罚立即消失；不外推完整产能ETA。

槽25火炮线需5钨、供3、缺2；卡车/飞机线的橡胶有缺口。
字段描述本条生产线的分配，不宣称已覆盖所有工厂、燃料和非制造需求。

## 原生来源与验证

验证构建SHA：7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5。
本国CCountry+0x11f8为CCountryResources，RTTI验证后读取四个CStrategicResourcePool。
原版cbe2d0序列化显示produced(+0x28)、imported(+0x188)、to_export(+0x450)、exported(+0x5b0)。
bccaf0以16字节项读取固定点数量和词法符号；源代码不直接调用资源分配器来“查询”。
CProductionStatus+0x430开始五个消费者各隔0x18，+0x10为实际分配；19fe790等原生更新写入该值。
生产线+0x58/0x64是32字节资源项数组，+8资源定义、+0x10供给、+0x18短缺；193a460按需求分配后写这些字段及+0xd8惩罚。
来源均在当前原生线程读取，数据和可用性参与行动版本；不接受原始指针参数。

独立只读校验器read_resource_reference.py核对国家池和消费者，read_production_reference.py核对逐线资源。
15项真实源码算术夹具覆盖供需相加、范围和工厂分配恒等式；不代替ABI验收。
实机证据在test/reports/20261026_resources，以verification.json及真实原生请求、前后状态为准。

## 后续交互

新建合同、伙伴额度与价格已见[正常进口](trade-imports.md)；调整/取消已接通，后续补配送条件及更广规则。
不能为了假装会贸易而赠送资源、改池值或调用作弊控制台。
制造重分配只是一种临时策略，不替代合同调整/取消、资源总平衡、能源或长期经营能力。

## 槽26历史验收与恢复差异

父模型将火炮5→3、支援5→7，军工总投入28不变；自然24h火炮需钨3、供3、缺0，原生惩罚-3000→0。
支援库存210→212，火炮121→122；并非原料充足、最优策略或已能主动贸易的证明，橡胶缺口仍在。
新建槽26后恢复，民工分配和8条线的资源分配保持一致，国家produced/to_export缓存则改变。
例如钢produced304→254、煤282→235，日期未变；独立读取同样变化，差异未在本轮完整归因。
所以pool_semantics=native_cached_totals_not_reload_stable，不保证国家缓存完全恢复等价。
保存文件哈希不变；保留失败断言，复用已完成的读档结果，不再发送同一次load或时间指令。
已接通的新建进口必须同时看最新原生合法性/可交易额度，不能用这些缓存列直接计算或伪造合同。

上述槽26阶段尚未主动进口；后续槽27已由正常合同让橡胶缺口归零，当前结果以[正常进口验收](trade-imports.md)及checkpoint为准。

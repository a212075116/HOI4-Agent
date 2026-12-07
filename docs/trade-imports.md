# 正常资源进口合同

## 当前能力

production.observe.trade返回本国可以发起的新进口报价及现有进口合同；trade.import通过原生CCreateTradeCommand创建合同。
只限本机单人隔离测试局、当前玩家国家和当前已验证构建；不是资源赠送或控制台旁路。
trade.import仍只创建新合同，不覆盖既有同伙伴/资源合同；[调整与取消](trade-contracts.md)现有独立语义动作。

## 模型交互

先读取最新production.observe，选trade.offers中的id，再提交：

```powershell
python tools/act.py --host <私有HOST> --pid <PID> production.observe
python tools/act.py --host <私有HOST> --pid <PID> trade.import --quote <报价ID> --units <资源数量>
```

持续会话使用operation=trade.import、parameter=报价ID、secondary=资源数量，带最新world及action_revision。
报价ID是内部不透明标识，不是地址；跨进程、读档、换国家后重新观察，不靠猜数值构造报价。

报价包含seller_id/tag、resource_type/name、suggested_units、unit_step、maximum_units、factory_cost_for_suggestion、per_factory_raw和quote_scale。
它调用原版可交易额度和价格函数，未硬编码“每厂永远8单位”；原版也可能只允许购买最后一小批。
数量必须满足原版步长或恰为可交易上限；当前输入上限1000000。
每次提交重查伙伴条件、额度、单厂兑换率和本国可支付工厂数，条件变化则拒绝，不静默加价。
目录最多512项，catalog_complete明确是否遍历完成；当前实机223项，覆盖7种资源而非只做橡胶。

现有合同包含伙伴、资源、requested_factories、allocated_factories及desired_resource_raw。
这是按原版整厂计价得到的资源容量；并不保证与输入量、到货量始终相同。
delivery_per_contract_available=false：尚未拆解每条合同的运输实收，实际到账用本国进口池及生产线供给核对。
contracts_complete=false时不能把部分列表说成全部合同。

## 接受、支付与到账必须分开

1. 原生队列接受命令不是完成；回执需等本国实际出现匹配合同及原生要求的工厂数/资源容量。
2. 合同要求工厂与实际分配工厂分开观察，不将待分配等同已支付。
3. 原生调度后再检查进口池、逐线缺口、民工预算和施工分配，不将合同存在直接叫作资源到账。
4. 超时/结果未知时保留请求ID与原生回执，先观察合同，不盲目再创建。

## 原生依据与安全边界

限定exe SHA：7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5。
CCreateTradeCommand主RTTI2a49150，原生构造1ba52e0、分配工厂1ba53d0、Check1ba56d0、Execute1ba54b0。
原生Check只验证对象存在，并不是完整贸易权限；接口额外复用贸易条目的国家有效、战争/关系阻断条件及正向贸易权重。
原生cad5a0查询额度、ca7cd0查询兑换率、ca8160计算价格，预算沿用e68350；不直接修改资源池。
Ctor填本国、伙伴、原生资源定义和数量后，交原版客户端2250b00；队列拥有对象。

重要类型区分：国家标签引用是4字节；若原函数需要8字节索引引用，必须用标签加bb5490返回的数据库索引。
不能将CCountry对象头的64位ID直接当成索引引用。首版零报价就是这个参数错误，已保留并纠正后实测。
现有合同经本国资源系统cb0e30查找；读取CResourceExchange的原生工厂分配与ca81f0资源容量。
合同数、伙伴、资源及要求/分配工厂数纳入行动签名，避免已创建合同而版本不变。
原版价格/合法性与即时额度仍是购买依据，不直接从非读档稳定的国家缓存池推导可交易余额。

## 实机证据

test/reports/20261026_trade保存报价、模型决策、原生请求/回执和独立合同/资源读取。
父模型选择原生ENG橡胶报价：建议8、步长8、上限16、费用1厂；不是先写死8再反推证明。
合同创建后独立看到buyer=GER、seller=ENG、requested_factories=1；自然24h后allocated=1。
进口池橡胶0→8，卡车/战斗机/近支/战术轰炸机的橡胶缺口全部归0。
民工39=消费品37+进口1+施工1，证明进口确实占用施工能力，而非免费资源。
无效报价、已有合同重复创建及超过额度请求均被原生入口拒绝，合同列表未增加。
20项真实源码边界夹具及6项Python决策检查不替代上述ABI/支付/到货证据。

## 未完成

调整/取消已另有单人实机验收；报价分页、运输逐合同实收与风险、战争/禁运动态矩阵、更广伙伴规则及完整多人仍未验收。
尚未提供完整资源总平衡、完整读档等价性或贸易最优策略。
不能将本场景1笔付费进口通过扩大为“整个正常玩家已完成”。

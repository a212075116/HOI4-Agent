# 显式替换正在研究的科技

## 契约

`research.start` 仍只接受空槽；`research.replace` 是独立语义动作，明确接受当前槽ID和新科技ID，不隐式更换其他槽。仅精确匹配 1.19.4.2 映像 SHA `bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037` 开放，旧构建及未知构建关闭替换，不影响其原有 start 路径。

模型必须读取同会话、同世界、同 action_revision 的 `research.observe`；`replacement_available` 为 true 时，持续会话快照同时公布 `research.replace`。新科技必须出现在当次原版 `CanResearch` 候选中，目标槽必须正研究其他科技，新科技不能已经占用任何槽。还要满足单人、暂停、原版控制就绪和请求期限。过期观察或无效输入拒绝，不盲重试。

桥接在游戏线程构造并检查原版 `CSetResearchCommand`，由原生队列执行；不写科技进度。成功回执只表示目标槽已观察到所选科技，不表示科技完成，也不承诺所有切换奖励、进度或模组语义都相同。命令的原版切换代价由游戏处理。

```powershell
python tools/act.py --host <私有HOST> --pid <PID> research.observe
python tools/act.py --host <私有HOST> --pid <PID> research.replace --slot <当前占用槽> --technology <当前候选ID>
```

持续会话使用 `operation: research.replace`、`parameter: 槽`、`secondary: 科技ID`，同时提交当前world、action_revision和决策理由。CLI必须显式传槽；不要复用其他时刻或其他战局的ID。

## 独立实机证据（2026-11-10）

同一私有德国局、PID 60708/world 2、1941.1.9.2 暂停状态，槽2的工兵III（511，超前357天）被模型改为原版当前候选 artillery3（223，超前0天），回执 completed/OK，日期不变；其余四槽科技不变。独立只读参考显示原工兵工作量2746956在替换后仍保留，新科技工作量为0。

随后原版自然推进840小时至1941.2.13.2并暂停，新科技工作量由0增至4095000，原工兵工作量仍为2746956；这是该局单次观测，不保证其他奖励或版本的切换规则。5个真实负例（替换为同科技、其他槽科技、用start覆盖占用槽、越界科技、过期版本）均拒绝且槽位/日期不变。

最终构建另从私有槽901139恢复：模型将槽2从 artillery3（223）替换为 advanced_radio（298），旧科技工作量4095000在切换后保留；自然推进240小时后新科技工作量为2170000，并保存槽901140。独立只读对照见 final-live-comparison.json。

静态只读分析显示新版命令检查校验槽范围、国家和CanResearch，执行路径将原生科技对象送入槽设置函数；实际运行才构成以上行为证据。旧版仅保留原有路径与合成回归，本轮未在旧版游戏实测替换。

证据：test/reports/20261110_research_replace/candidate-play/session.json、replacement-live-comparison.json、live-negative-replacements.json 和 static-command-v4.json。原始用户插件和正式存档未覆盖。

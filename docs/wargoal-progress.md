# 本国正当化进度与原始已完成目标观察

## 使用与范围

沿用politics.observe，在politics.diplomacy.war_justification.progress_observation新增catalog_version=1数据，不新增命令或改变请求协议。只读取本国CPoliticalStatus持有的CTimedWargoalActivity，以及本国CDiplomacyStatus持有的原始CWarGoal实例。

- available：整组读取与验证是否成功；false时空数组不是“没有活动”的证据。
- active：activity_index、目标国家、目标类型、所选公开州、required_work_raw、daily_rate_raw、completed_work_raw、progress_raw、completion_threshold_reached、native_remaining_days。
- 原始工作量以字符串保留整数；fixed_scale=100000。progress_raw来自原版进度函数，不直接把工作量比例当成所有场景的进度。
- native_remaining_days来自原版剩余天数函数，是当前估计，不保证未来修正、政治变化或事件不会改变它；原版INT_MAX不可用值输出null。
- finished_instances：本国原始已完成目标储存项的当前列表索引、目标、类型及州；不是完整宣战资格目录。
- declaration_eligibility_available=false，实例的can_declare_war为null。不能凭计时活动消失、达到阈值、或有一个原始实例就宣战。

根层兼容字段finished_goals_observed仅表示已完成实例储存观察可用，**不是已经存在完成目标**；必须看finished_instances内容。目前实机为空。正向非空目录目前只有合成读取测试，尚未自然触发验收。

未开始候选的justification_options仍保留duration_available=false；本接口的剩余天数针对已经存在的本国准备活动，不冒充所有候选的预测报价。

## 原生依据与边界

本国owner+f90是CPoliticalStatus（294fda8），活动数组+8/count14；owner+f88是CDiplomacyStatus（2961ce8），不是此前检查点简称中的CWarGoalStatus。严格检查类型、容量、数量、本国actor、目标存在、目标类型及州ID；不扫描外国活动或隐藏敌军。

CTimedWargoalActivity（2944ab0）的工作字段18/20/28与原版ad9ed0进度、ad80c0剩余函数交叉见证。读取前验证整数范围及原生日期分支前置条件，避免向原版除法传入坏数据。原生无日期常量不输出成虚假日期。

本国外交状态的68/count74是原始目标实例数组；CWarGoal（29e0058）由原构造与序列化见证source/target/type/states布局。严格验证本国来源、类型和公开州对象，但尚未复现自然完成后的非空实例，也不提供到期或完整资格判断。

新增观察进入外交/政治签名和action_revision；不可用状态也混入不同标记。批内复用已验证绑定，不跨帧缓存活动授权。原版getter使用栈上返回值；不写活动、日期、资源，不创建/赠送目标。

## 实机结果（2026-10-27）

事先说明重启，PID29068/world2恢复槽71至1936.12.6.2。真实DEN25州912活动显示required24000000、rate100000、done0、native progress0、native remaining240。

父模型通过PlayerSession指定24小时正常准备（科研和国策继续、全局关注条件保留），原版五档实际推进24小时并暂停至1936.12.7.2。done100000、progress416、remaining239；当前finished_instances=[]，无宣战。独立外部只读核对本国工作字段、原生无日期分支及比例/剩余公式一致。新存72，不覆盖71。

317项Python、21项观察测试、16项实际原生读取/预调用边界夹具及3种实际JSON输出形态通过。getter在夹具中模拟，真正函数调用及一天变化由实机另证。合成“进度阈值达到”仍不输出宣战资格，验证不会混同完成条件。
证据：test/reports/20261027_wargoal_observation/的restored、after-one-day、independent-after-one-day、player/session、native-fixture-release。首次独立JSON夹具漏包外层对象导致解析失败，已修正夹具并保留错误；不是游戏读取失败。

## 后续缺口

自然完成后的非空目标、原版资格和正常宣战现已有[独立实机验收](war-declaration.md)；本页原始实例视图仍不直接输出资格。目标到期和更广类型仍未验收；受限正常取消已另有[实机证据](wargoal-cancel.md)。还应为新完成目标设计清晰的暂停交接，不能让长等待越过关键机会；不为测试盲等240天或强制完成。

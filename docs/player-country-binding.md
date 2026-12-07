# 国家上下文 getter 的静态证据

日期：2026-10-25。静态与夹具依据如下；后续CHI/GER隔离实机核对已通过，见[实机验收](live-acceptance.md)。

## 调用链

1. 当前映像中`player_country`字符串被RVA0x204e10、0x20b5f0的遥测路径引用；后者调用者从core.app根对象的虚表+0xa0获取国家上下文。
2. `player_country_status`路径RVA0x213600也调用传入对象的虚表+0xa0，取其返回的正整数国家tag并解析国家对象。
3. CInGameIdler主虚表的槽20对应这个接口。getter末段从同一core.gamestate根取primary/fallback：primary为正用primary，否则用fallback，返回字段地址。
4. 原有var64加载逻辑已经使用同样两字段；此次重新从getter机器码验证其语义，而不是凭字段旧名字推测。

## 两个映像

| 映像SHA前缀 | CInGameIdler表RVA | getter RVA | GS根RVA | 字段 |
|---|---|---|---|---|
| 7dc947be34970da1 | 0x2968ff0 | 0xb3c380 | 0x332f260 | 0x520 / 0x524 |
| 46ebb324d734a296 | 0x2940240 | 0xb316e0 | 0x3302770 | 0x520 / 0x524 |

getter总长287字节，由3个连续异常展开分片组成。不能只用首个pdata区间，否则会漏掉真正的返回段。
源码用RTTI槽和展开信息定位，不把上表RVA作为生产常量；仅测试的当前映像期望值固定。
备份映像只证明静态定位可复现，没有批准或执行其运行时，也没有当前映像之外的国家运行夹具结论。

## fail closed

新增diag.player_country为RTTI派生槽，不增加.symbols文件中的地址键。
整个getter文件/加载字节、加载槽、RTTI、GS根与两字段都一致才读取；不调用原生getter，避开断言、TLS及潜在写入。
只接受CInGameIdler对象，拒绝FrontEnd同接口，以免把选国状态误报为游戏中的玩家。
主/备用字段和GS/对象前后核对，值非正或读取失败明确拒绝。
输出是opaque native_country_tag整数；尚未证明其三字母文本映射，也不当作直接数组索引。

## 复现

```powershell
python tools/research_player_country.py --image "D:/SteamLibrary/steamapps/common/Hearts of Iron IV/hoi4.exe" --symbols bindings/7dc947be34970da1e1c787bcddbe7f62b610ff258aebf8f06aa8b348f3a031d5.symbols --output test/reports/country-witness.json
```

输出记录映像SHA、RTTI、槽、完整getter哈希、返回段机器码和字段交叉校验；始终标记runtime_approved=false。
本轮报告：test/reports/20261025_player_binding/。IDA辅助启动/REA反编译链路失败，已保留错误；本结论来自PE与Capstone直接反汇编，不冒充反编译结果。

## 后续

先接真实载入/卸载生命周期，再安排隔离部署中换国、退回菜单、读档和未知绑定拒绝验证。
未执行换国命令或使用视觉；CHI/GER分别通过启动参数创建新局，独立读取游戏标签表确认ID38/1对应CHI/GER。
标签核对是开发验证，当前Agent字段tag仍为null；没有部署覆盖原项目，自主游玩仍未验收。

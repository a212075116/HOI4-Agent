# 本国控制占领区的普通移动

## 行为

普通military.move不再要求目标所有者等于本国；目标必须是有公开owner/controller的已支持陆地连接，且controller为当前本国。中立国/盟国/敌国控制区不因本改动放开。攻击仍根据原版当前战争关系，不把进入占领区称为攻击。

OrdinaryFriendlyTarget由OrdinaryTarget执行前置门及OrdinaryOptionJson查询共用。完整本国师引用、相邻目标、单人暂停/世界/revision、原版CMoveCommand检查与原版路径预检、正常队列、完成后的观察全部保留。战略转移原有更窄范围不变。不写位置、占领或所有权。

## 使用

先military.order_options查询指定完整师引用；选择legal_move=true目标，再military.move并提供同师和目标。查询由PlayerSession保留当前报价，动作后报价消耗；自然运行后核对实际位置和路径清空。

## 证据

test/reports/20261027_occupied_move记录旧版同日期6235→3206目标owner25/controller1被拒、新版原生Check/路径结果及真实移动。54项实际源码公共门夹具覆盖己方控制、敌方/无控制、所有者和连接范围；夹具不是原版路径或到达证明。369Python回归保留。

完整补给网络、瓶颈和补给枢纽机动车化操作尚未接通，普通移动成功不代表解决补给不足。完整非视觉玩家目标仍未完成。

## 实机结果

预告后恢复槽106至1937.11.13.2，新PID88632/world2。相同6235→3206、owner25/controller1路线由旧legal_move=false变为原版检查通过true，legal_attack保持false。装甲4594正常行军，48小时后部分进度、84小时后遭遇防御中断、132小时段进度满但仍受战斗阻挡；再48小时后实际到3206、destination0、站立无战斗。预计段耗时不能替代到达证明。

第二个正常轮换命令将步兵04从13263向Kolding3277移动；后续观察它位于3341，反映原前线仍会再分配，不将该结果伪称持续驻守Kolding。主验收以脱离自动计划的装甲实际到Viborg为准。最终1937.11.20.14保存110，合计180真实小时，读档不计。

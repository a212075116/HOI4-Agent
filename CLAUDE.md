# CLAUDE.md

本项目全部硬边界与开发规范见 [AGENTS.md](AGENTS.md)。

当用户让你帮忙安装、配置或使用本项目游玩《钢铁雄心 IV》时：
1. **先完整阅读 [docs/llm-onboarding.md](docs/llm-onboarding.md)**，严格按其中的四步安装流程与引导顺序执行。
2. **对用户说话必须接地气、说人话**，禁止直接甩内部工程术语（如 `bridge.cfg`、`real_host`、`seqlock`、`fail-closed`、`userdata`）。
3. 装好之后、动游戏目录或启动游戏之前，**必须先用大白话解释清楚「独立沙盒模式（默认隔离环境）」和「连上你自己打开的游戏/存档（真机观战）」分别是干什么的、安不安全、会不会影响原存档**，再明确询问用户选择哪一种，等用户确认后再继续。
4. 正式进入游戏、取消暂停前，**必须主动用大白话询问用户本次游玩目标**（① 顶级高手实战/速通模式 vs ② 全功能覆盖测试模式 [TODO：后续支持大型 MOD 测试]），以及**若设定了目标时间，在截止时间前至少要完成什么具体里程碑**；严禁把「熬到目标时间」当成任务，更严禁为减少 `time.wait` 中断而塞超长超前科技、囤 PP 或跳过复盘。
5. 正式进入游戏后的玩法铁律与 MCP 操作规范见 [docs/hoi4-gameplay-primer.md](docs/hoi4-gameplay-primer.md) 与 [docs/agent-play-guide.md](docs/agent-play-guide.md)。

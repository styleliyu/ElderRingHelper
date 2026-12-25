# ElderRingHelper 项目交接

- **线上生产现行运行态**：应用提交 `1b86e56`（`player-v3`，三库目录 `3,961 / 5,772 / 4,332`，机制 `10 / 18 / 13`）。生产服务器与原本地发布目录均未变动。
- **本地 `main` 最新已完成（待授权推送与生产切换）**：已完成 [v0.3.2 质量治理、检索与详情性能优化](releases/v0.3.2/EXECUTION.md)（批次 A–E + 架构收尾 + 目录与文档整理），隔离验证目录为本地忽略路径 `artifacts/rag/audit-7632ef3/release-E/`（`player-v4`，三库目录 `3,961 / 5,772 / 4,301`，8/8 `serving-reads.sqlite3` 实测装载与搬迁全绿）。

## 接手步骤

1. 从[项目总指导](PROJECT.md)和[系统架构](architecture/OVERVIEW.md)确认模块分工与跨层边界门禁（`config/rag/architecture-boundaries.json`）。
2. 三库发布门槛与图片/构建号以 [config/rag/catalog-release.json](../config/rag/catalog-release.json) 与[图鉴手册](guides/CATALOG.md)为准；脚本清单见 [scripts/README.md](../scripts/README.md)。
3. 开发分支已跑完 Phase 0 离线对比，M1 与 M2 在本机验证，默认关闭。按[多模态方案](plans/MULTIMODAL-DRAFT.md)核对可选包、拒识和容量，同时启动法环重铸来源核验与现有三库对照。按[版本路线](ROADMAP.md)推进至 v0.7 稳定性验收。每批按[工程要求](ROADMAP.md#每批开发与验收的工程要求)收敛依赖、核对模块契约并复测性能。原审计批次 F 见[项目待办](project/BACKLOG.md)。
4. 普通 `main` 推送会触发 GitHub Actions 自动部署。待正式将 `player-v4` 切换上线时，须同步部署代码与配套 8 份 `serving-reads.sqlite3`（保留重回巅峰引用的原版历史基线、两份图片映射、图包与生产反馈目录），并按[部署手册](deployment-linux.md)分别核验容器与公网静态资源；纯文档同步提交使用 `[skip ci]`。

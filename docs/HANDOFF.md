# ElderRingHelper 项目交接

- **线上生产现行运行态**：应用提交 `1b86e56`（`player-v3`，三库目录 `3,961 / 5,772 / 4,332`，机制 `10 / 18 / 13`）。生产服务器与原本地发布目录均未变动。
- **本地 `main` 最新已完成（待授权推送与生产切换）**：已完成 [v0.3.2 质量治理、检索与详情性能优化](releases/v0.3.2/EXECUTION.md)（批次 A–E + 架构收尾 + 目录与文档整理），隔离验证目录为本地忽略路径 `artifacts/rag/audit-7632ef3/release-E/`（`player-v4`，三库目录 `3,961 / 5,772 / 4,301`，8/8 `serving-reads.sqlite3` 实测装载与搬迁全绿）。

## 接手步骤

1. 从[项目总指导](PROJECT.md)和[系统架构](architecture/OVERVIEW.md)确认模块分工与跨层边界门禁（`config/rag/architecture-boundaries.json`）。
2. 三库发布门槛与图片/构建号以 [config/rag/catalog-release.json](../config/rag/catalog-release.json) 与[图鉴手册](guides/CATALOG.md)为准；脚本清单见 [scripts/README.md](../scripts/README.md)。
3. **开发分支已进入 v0.7 本地验收。** [视觉检索](guides/VISUAL-REHEARSAL.md)支持文字、图片与相似图标。[法环重铸、GRACEBORNE、Clever 招式包与鬼武者](guides/MOD-GUIDES.md)的双语指南已进入七库候选。重铸完整主包仍缺获准输入。已实现[Mod 版本跟踪](guides/MOD-VERSIONS.md)、[复合条件](guides/SEARCH-CONDITIONS.md)和[公开目录与引用](guides/PUBLIC-PAGES.md)。先核对[当前状态](project/CURRENT-STATE.md)与[版本路线](ROADMAP.md)，再按 [F 批次缺口](project/BACKLOG.md)查验数据修正。按[架构要求](ROADMAP.md#每批开发与验收的工程要求)隔离改动并测量性能。
4. 普通 `main` 推送会触发 GitHub Actions 自动部署。待正式将 `player-v4` 切换上线时，须同步部署代码与配套 8 份 `serving-reads.sqlite3`（保留重回巅峰引用的原版历史基线、两份图片映射、图包与生产反馈目录），并按[部署手册](deployment-linux.md)分别核验容器与公网静态资源；纯文档同步提交使用 `[skip ci]`。

# ElderRingHelper 项目交接

**[v0.9.0 发布记录](releases/v0.9.0/EXECUTION.md)** 区分公开站点、本机完整资料和待审核内容。本版沿用 v0.8.0 十库。线上状态以[服务清单](https://rag.still-fantasy.com/v1/datasets?include_unavailable=true)及实际部署记录为准。优先用本次切换前的十库快照回退，旧七库只用于历史复验。

## 接手步骤

接手 Wiki 工作，先读[本地进度与复验入口](project/wiki/PROGRESS.md)、[设计总纲](project/wiki/README.md)与[任务依赖](project/wiki/DELIVERY.md)。按[资料使用范围](project/wiki/SOURCES.md)核对每个新增字段，按[协作约定](project/wiki/COLLABORATION.md)分派 Orca 原生聊天。下列步骤和整包检查针对已有版本。工作树中的点位、同物对照和图鉴审核均有独立状态，开发完成不自动改变公开权限。

1. 按[项目总指导](PROJECT.md)确认用户流程，按[系统架构](architecture/OVERVIEW.md)和[跨层依赖配置](../config/rag/architecture-boundaries.json)核对改动范围。[版本路线](ROADMAP.md)区分功能里程碑与整包发布。
2. 对照[当前状态](project/CURRENT-STATE.md)核对三个游戏库、重回巅峰的原版基线和七份图鉴。确认索引、图片和登记的版本逐库一致。
3. 验证[条件检索](guides/SEARCH-CONDITIONS.md)、[公开页面](guides/PUBLIC-PAGES.md)和[视觉检索与容量](guides/VISUAL-REHEARSAL.md)。保留上个可运行整包和反馈。工具入口见[脚本清单](../scripts/README.md)。

## 整包验收

本地十库服务可用后，执行 `uv run python scripts/verify_catalog_release.py --port 8768 --current-atlas --deep`。核对十库 17,608 条与 11,100 条配图。逐条检查图鉴详情与图标，抽查双语检索。公开图鉴只显示文字，线上复核按[部署手册](deployment-linux.md)进行。历史七库另用 `--player-v5 --deep`，端口按实际调整。

## 发布与回退

按[部署手册](deployment-linux.md)操作。自动部署沿用服务器当前的运行环境和私有挂载。更换数据、模型或配置时需要单独准备并验证新的完整组合。推送前先确认目标分支和 HEAD 提交消息，触发方式见 [GitHub Actions 工作流](../.github/workflows/deploy.yml)。

| 操作 | 工作流行为 |
|---|---|
| 推送 `release/**` 分支 | 仅运行验证，供候选发布前检查 |
| 正常推送 `main` | 验证通过后自动部署 |
| 推送 `main`，HEAD 提交消息含 `[skip deploy]` | 保留验证，仅跳过此次自动部署 |
| 在 `main` 手动运行 `workflow_dispatch` | 验证通过后重新部署，即使 HEAD 消息含 `[skip deploy]` |
| 在其他分支手动运行 `workflow_dispatch` | 仅运行验证 |

若先手工发布整包，在冻结候选前就把 `[skip deploy]` 写入拟发布的 HEAD 提交消息。先验证 `release/**`，手工发布该 SHA 并复核服务后，再将 `main` 快进到**同一 SHA**。事后修改提交消息会改变 SHA。普通 `main` 推送仍沿用自动部署流程。

发布后核对实际提交、各库可用性、静态图标、公开页面与回退能力。以生产复验结果更新[生产交付记录](project/CURRENT-STATE.md#生产交付记录)及中英文 README。若回退，按恢复后的实际版本记录。

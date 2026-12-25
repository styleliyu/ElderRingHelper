# ElderRingHelper 项目交接

**[线上版本 v0.7.0](https://rag.still-fantasy.com/ui/) 使用 `player-v5` 和四份独立指南。** 七库共 14,272 个目录主条。三份游戏数据库开放文字搜图、图标上传和相似检索。发布提交为 `f209eb4`，范围与实测见[当前状态](project/CURRENT-STATE.md)和[七库发布记录](releases/v0.7.0/EXECUTION.md)。

## 接手步骤

1. 按[项目总指导](PROJECT.md)确认用户流程，按[系统架构](architecture/OVERVIEW.md)和[跨层依赖配置](../config/rag/architecture-boundaries.json)核对改动范围。[版本路线](ROADMAP.md)区分功能里程碑与整包发布。
2. 对照[目录发布清单](../config/rag/catalog-release.json)和[图鉴手册](guides/CATALOG.md)检查三个游戏库及重回巅峰所需的原版基线。按[玩法指南](guides/MOD-GUIDES.md)逐份核对四库，确认注册表、检索与详情构建、图包、映射和模型摘要属于同一候选。运行七库目录检查时显式指定 `--catalog-version player-v5`，并为每份指南传入一次 `--guide-pin`。
3. 复查七库目录和 16 份读取投影，验证[条件检索](guides/SEARCH-CONDITIONS.md)、[公开页面](guides/PUBLIC-PAGES.md)和[视觉检索与容量](guides/VISUAL-REHEARSAL.md)。切换期间保留上个可运行整包与对应的基线、图片及配置，反馈单独保留。工具入口见[脚本清单](../scripts/README.md)。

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

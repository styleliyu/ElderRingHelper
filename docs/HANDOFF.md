# ElderRingHelper 项目交接

**2026-12-30 · 界面与工程改动已合入 `main`，保留一个主工作树。** 本轮沿用 v0.15.0 和原有十库。查看[本轮变更与验收](releases/v0.15.0/EXECUTION.md#12-月-30-日应用更新)及[生产交付记录](project/CURRENT-STATE.md#生产交付记录)。补充资料和恢复副本保存在本机。

| 需要确认的事 | 查阅入口 |
|---|---|
| 正式交付了什么，哪些内容只能在本机看 | [当前状态](project/CURRENT-STATE.md) · [来源与公开边界](project/wiki/SOURCES.md) |
| 从哪里体验本机功能 | [版本入口与抽看记录](project/wiki/PROGRESS.md) · [专题导航](project/wiki/TOPICS.md) |
| 需求是否满足、还缺什么依据 | [74 项需求](project/wiki/CHECKLIST.md) · [项目待办](project/BACKLOG.md) · [验收场景](project/wiki/DELIVERY.md) |
| 怎样接续和维护 | [工作区保留规则](guides/WORKSPACE.md) · [协作](project/wiki/COLLABORATION.md) · [脚本](../scripts/README.md) · [文档目录](README.md) |

## 本地提交后的接续顺序

1. 在主工作树执行 `git status -sb`、`git log -5 --oneline` 和 `git worktree list`。合并提交 `88e06e9` 的两个父提交分别保留工程优化与界面修改。新增采集资料留在主工作区的忽略目录中，尚未写入正式库。
2. 本机从 `artifacts/rag/INDEX.md` 查当前入口、恢复记录及复测步骤。`integration-1230` 保留移除开发树前的合并快照，包含工程记录、界面截图、十库采集表和迁移清单。接手其他机器时，按[工作区规则](guides/WORKSPACE.md)另行核对私有输入，Git 克隆仅包含受版本控制的文件。
3. 按[本机复核步骤](project/wiki/PROGRESS.md#如何复核)核实服务端口、资料版次和公开范围。规划发布时，单独确认候选提交、各库许可、可用恢复点和部署触发条件。

## 整包验收

应用发布检查与 v1.0 整体验收分开记录。本轮复核范围见[本机进度](project/wiki/PROGRESS.md)，旧批次的通过数、包体大小与失败项见[开发快照](archive/wiki/GRAYSBY-PROGRESS-2026-12-29.md)和[历史性能记录](project/wiki/PERFORMANCE.md)。历史冻结输入缺失时单独列出受阻项，保留原判定条件。

- 按[本机复核步骤](project/wiki/PROGRESS.md#如何复核)验证当前候选。十库使用 `--current-atlas --deep`。历史七库的 `--player-v5` 单独复验。本机公开模拟与完整十库分开记录。
- 对照[条件检索](guides/SEARCH-CONDITIONS.md)、[公开页面](guides/PUBLIC-PAGES.md)和[视觉检索](guides/VISUAL-REHEARSAL.md)核实公开范围。尤其要确认受限正文和检索片段不会随旧投影重新开放。
- 更换应用、数据、模型或配置时，分别记录候选提交和实际装配。保留上一个可运行整包、停用决定和反馈。回退前按[当前许可](project/wiki/SOURCES.md#交付后的本机投影复查)重新核对。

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

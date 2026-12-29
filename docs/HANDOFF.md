# ElderRingHelper 项目交接

**2026-12-29 · [v0.15.0 应用交付范围](releases/v0.15.0/EXECUTION.md)**　沿用上次部署的十库、模型和配置。[功能清单](project/wiki/PROGRESS.md)包含本机功能，公开范围和实际部署状态以运行记录为准。

| 需要确认的事 | 查阅入口 |
|---|---|
| 正式交付了什么，哪些内容只能在本机看 | [当前状态](project/CURRENT-STATE.md) · [来源与公开边界](project/wiki/SOURCES.md) |
| 从哪里体验本机功能 | [版本入口与抽看记录](project/wiki/PROGRESS.md) · [专题导航](project/wiki/TOPICS.md) |
| 需求是否满足、还缺什么依据 | [74 项需求](project/wiki/CHECKLIST.md) · [项目待办](project/BACKLOG.md) · [验收场景](project/wiki/DELIVERY.md) |
| 怎样接续和维护 | [工作区保留规则](guides/WORKSPACE.md) · [协作](project/wiki/COLLABORATION.md) · [脚本](../scripts/README.md) · [文档目录](README.md) |

## 本地提交后的接续顺序

1. 在当前工作树执行 `git status -sb`、`git log -3 --oneline` 和 `git worktree list`。主工作树使用 `main`，`graysby` 使用 `styleliyu/takeover-project-lead`。两者共享 Git 历史，各自保留本机资料和生成物。发布以 `997a2bc` 为上游基线，本机开发历史单独保留。
2. 本机预览和输入说明保存在开发树的忽略文件 `artifacts/rag/atlas-graysby/RESUME.md`。核实服务监听和资料版次后打开[原版首页](http://127.0.0.1:8985/ui/?dataset=eldenring#/home)或[多库首页](http://127.0.0.1:8985/ui/?datasets=convergence,eldenring#/home)。本机完整资料不得向外转发。
3. 部署前后都要核对公开许可、候选构建和可用恢复点。人物星云图、地图与英文优化继续暂停，保留现有 95 篇专题。整体 UI 升级、性能与架构调整另行安排。

## 整包验收

应用发布检查和 v1.0 整体验收分开记录。旧批次的通过数、包体大小与失败项见[开发快照](archive/wiki/GRAYSBY-PROGRESS-2026-12-29.md)和[历史性能记录](project/wiki/PERFORMANCE.md)。此前 Python 全仓运行出现过失败并中途停止，缺少冻结输入的项目需单列，不能用当前库替代。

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

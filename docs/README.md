# ElderRingHelper 文档与交接

从[项目交接](HANDOFF.md)开始。当前线上运行态与本地主线验收态见[当前状态](project/CURRENT-STATE.md)，最新一轮质量与性能治理记录见 [v0.3.2 交付记录](releases/v0.3.2/EXECUTION.md)，下一轮优先方向见[版本路线](ROADMAP.md)与[多模态库设计草案](plans/MULTIMODAL-DRAFT.md)。

| 要做什么 | 入口 |
|---|---|
| 快速接手当前分支、数据绑定与未推上线边界 | [项目交接](HANDOFF.md) |
| 了解玩家使用路径、系统分工和协作约定 | [项目总指导](PROJECT.md) |
| 查最新交付状态、版本路线与剩余待办 | [当前状态](project/CURRENT-STATE.md) · [版本路线](ROADMAP.md) · [项目待办](project/BACKLOG.md) |
| 查下一轮首项（v0.4.0 多模态库）方案草案 | [多模态库设计草案](plans/MULTIMODAL-DRAFT.md) · [数据集与图标约束](plans/DATASETS.md) |
| 查生产站、GitHub Actions、服务器目录、数据激活与恢复 | [服务器与部署](deployment-linux.md) |
| 查已结束版本、历史审查与旧设计 | [历史档案](archive/README.md) |

## 按任务查技术资料

| 用途 | 文档 |
|---|---|
| 代码目录、脚本分类与本地启动 | [仓库 README](../README.md) · [工作区说明](guides/WORKSPACE.md) · [脚本说明](../scripts/README.md) · [Web 手册](guides/WEB.md) |
| 服务端模块、数据流与跨层边界门禁 | [系统架构](architecture/OVERVIEW.md) · [跨层依赖配置](../config/rag/architecture-boundaries.json) |
| 三库图鉴维护、发布清单与验收 | [图鉴手册](guides/CATALOG.md) · [发布清单](../config/rag/catalog-release.json) |
| 数据来源、标准库、投影与详情构建 | [多库契约](plans/DATASET-CONTRACT.md) · [离线标准库](plans/STANDARD-STORE.md) · [数据层](guides/DATA-MODEL.md) · [详情构建](guides/DETAIL-BUILD.md) · [本地解包](guides/UNPACKING.md) |
| 配置、MCP 与历史评测口径 | [配置说明](../config/README.md) · [MCP 手册](guides/MCP.md) · [评测说明](../evals/README.md) · [历史检索指标](METRICS.md) |
| 第三方来源许可 | [支线来源与许可](licenses/questlines/README.md) |

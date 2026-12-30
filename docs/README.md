# ElderRingHelper 文档与交接

**2026-12-30** · [v0.15.0 应用更新](releases/v0.15.0/EXECUTION.md#12-月-30-日应用更新) · [十库和公开限制](project/CURRENT-STATE.md) · [工作区与恢复](guides/WORKSPACE.md) · [上一版记录](releases/v0.9.0/EXECUTION.md)

## 使用与查阅

| 要做什么 | 入口 |
|---|---|
| 浏览、检索、恢复阅读位置 | [Web 手册](guides/WEB.md) · [按数值、战技或路线查找](guides/SEARCH-CONDITIONS.md) |
| 确认游戏版本和 Mod 收录内容 | [版本核对](guides/MOD-VERSIONS.md) · [独立玩法指南](guides/MOD-GUIDES.md) |
| 查看公开页面、站点地图和引用方式 | [公开页面与引用](guides/PUBLIC-PAGES.md) |

## 接手开发

1. 先读[项目交接](HANDOFF.md)，核实工作树、资料版次与验证记录。项目目标和系统分工见[项目总指导](PROJECT.md)。
2. 从[本机进度](project/wiki/PROGRESS.md)找操作入口，用[逐项核对表](project/wiki/CHECKLIST.md)确认覆盖范围。对照[版本路线](ROADMAP.md)和[项目待办](project/BACKLOG.md)确认下一步。
3. 开发 Wiki 时，从[设计总纲与专题目录](project/wiki/README.md)进入各模块。按[任务与验收](project/wiki/DELIVERY.md)核对场景，补资料前先查[来源许可](project/wiki/SOURCES.md)，并行工作见[协作约定](project/wiki/COLLABORATION.md)。

## 按任务查技术资料

| 用途 | 文档 |
|---|---|
| 代码目录、脚本分类与本地启动 | [仓库 README](../README.md) · [工作区说明](guides/WORKSPACE.md) · [脚本说明](../scripts/README.md) |
| 服务端模块、数据流与跨层边界门禁 | [系统架构](architecture/OVERVIEW.md) · [跨层依赖配置](../config/rag/architecture-boundaries.json) |
| 图鉴维护与目录发布 | [图鉴手册](guides/CATALOG.md) · [缺口复核](guides/CATALOG-GAPS.md) · [发布清单](../config/rag/catalog-release.json) |
| 多模态方案与图标复用约束 | [多模态库设计](plans/MULTIMODAL-DRAFT.md) · [数据集与图标约束](plans/DATASETS.md) |
| 数据来源、标准库、投影与详情构建 | [多库契约](plans/DATASET-CONTRACT.md) · [离线标准库](plans/STANDARD-STORE.md) · [数据层](guides/DATA-MODEL.md) · [详情构建](guides/DETAIL-BUILD.md) · [本地解包](guides/UNPACKING.md) |
| 配置与集成 | [配置说明](../config/README.md) · [MCP 手册](guides/MCP.md) |
| 评测方法与历史结果 | [评测说明](../evals/README.md) · [检索指标](METRICS.md) · [视觉检索与容量](guides/VISUAL-REHEARSAL.md) · [问答质量](guides/ANSWER-QUALITY.md) |
| 第三方来源许可 | [支线来源与许可](licenses/questlines/README.md) |

## 部署与历史记录

- [服务器与部署](deployment-linux.md)说明生产站、GitHub Actions、数据激活与恢复流程。
- [本机开发批次记录](archive/wiki/GRAYSBY-PROGRESS-2026-12-29.md)保留逐批操作与抽查范围。早期三库治理见 [v0.3.2 交付记录](releases/v0.3.2/EXECUTION.md)，其他旧版材料见[历史档案](archive/README.md)。

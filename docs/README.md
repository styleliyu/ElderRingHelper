# ElderRingHelper 文档与交接

先看 [v0.9.0 发布记录](releases/v0.9.0/EXECUTION.md)了解 Wiki 的公开范围、本机功能和复验结果。[当前状态](project/CURRENT-STATE.md)列出十库内容与限制。[项目交接](HANDOFF.md)说明源码更新与整包切换。[Web 手册](guides/WEB.md)介绍检索与分享。

| 要做什么 | 入口 |
|---|---|
| 核对候选版本、数据绑定、验证分支与部署触发条件 | [项目交接](HANDOFF.md) |
| 接手 Wiki 规划、资料补全与多窗口协作 | [设计总纲](project/wiki/README.md) · [任务与验收](project/wiki/DELIVERY.md) · [来源许可](project/wiki/SOURCES.md) · [协作约定](project/wiki/COLLABORATION.md) |
| 了解玩家使用路径、系统分工和协作约定 | [项目总指导](PROJECT.md) |
| 查最新交付状态、版本路线与剩余待办 | [当前状态](project/CURRENT-STATE.md) · [版本路线](ROADMAP.md) · [项目待办](project/BACKLOG.md) |
| 查询游戏版本、Mod 收录范围与来源 | [Mod 版本核对](guides/MOD-VERSIONS.md) · [独立玩法指南](guides/MOD-GUIDES.md) |
| 按名称、数值、战技、路线或外观查找词条 | [条件检索](guides/SEARCH-CONDITIONS.md) · [视觉检索与容量](guides/VISUAL-REHEARSAL.md) |
| 核对中英文页面、站点地图、引用与问答证据 | [公开页面与引用](guides/PUBLIC-PAGES.md) · [问答质量](guides/ANSWER-QUALITY.md) |
| 查生产站、GitHub Actions、服务器目录、数据激活与恢复 | [服务器与部署](deployment-linux.md) |
| 查三库治理、历史审查与旧设计 | [v0.3.2 交付记录](releases/v0.3.2/EXECUTION.md) · [历史档案](archive/README.md) |

## 按任务查技术资料

| 用途 | 文档 |
|---|---|
| 代码目录、脚本分类与本地启动 | [仓库 README](../README.md) · [工作区说明](guides/WORKSPACE.md) · [脚本说明](../scripts/README.md) · [Web 手册](guides/WEB.md) |
| 服务端模块、数据流与跨层边界门禁 | [系统架构](architecture/OVERVIEW.md) · [跨层依赖配置](../config/rag/architecture-boundaries.json) |
| 游戏库图鉴维护、指南核验与目录发布 | [图鉴手册](guides/CATALOG.md) · [指南构建与撤回](guides/MOD-GUIDES.md) · [发布清单](../config/rag/catalog-release.json) |
| 多模态方案与图标复用约束 | [多模态库设计](plans/MULTIMODAL-DRAFT.md) · [数据集与图标约束](plans/DATASETS.md) |
| 数据来源、标准库、投影与详情构建 | [多库契约](plans/DATASET-CONTRACT.md) · [离线标准库](plans/STANDARD-STORE.md) · [数据层](guides/DATA-MODEL.md) · [详情构建](guides/DETAIL-BUILD.md) · [本地解包](guides/UNPACKING.md) |
| 配置、MCP 与历史评测口径 | [配置说明](../config/README.md) · [MCP 手册](guides/MCP.md) · [评测说明](../evals/README.md) · [历史检索指标](METRICS.md) |
| 第三方来源许可 | [支线来源与许可](licenses/questlines/README.md) |

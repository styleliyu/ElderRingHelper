# 当前项目状态

**2026-12-30 · [v0.15.0 程序与网页](../releases/v0.15.0/EXECUTION.md#12-月-30-日应用更新)**　公开范围、可用资料和本机功能分开记录。

| 范围 | 已有内容 | 适用边界 |
|---|---|---|
| [公开阅读](../releases/v0.15.0/EXECUTION.md) | 跨库切换、词条预览与并读、目录关联。原版 95 篇双语专题，包含 4 个收集系列、10 篇主题阅读和 81 篇玩法 | 部分词条仅有名称、图片和目录信息。底图、详细参数、获取路线和未经核定的图鉴图片受使用限制 |
| [本机开发](wiki/PROGRESS.md) | 跨库阅读、工坊与配装、首领与支线、Mod 对照、组合检索、截图复核、首页与专题已接入。[原版专题](wiki/TOPICS.md)共 95 篇作者稿，追忆和支线索引另计 | 开发版本号对应功能分组。桌面和窄屏仅抽查了部分路径，覆盖和未验收项见[逐项核对表](wiki/CHECKLIST.md) |
| [本机公开模式复查](wiki/SOURCES.md#交付后的本机投影复查) | 旧投影中 22 个原版中文概述依赖限本机资料，本机模拟公开访问时已收起相关正文 | 不能从本机可读内容推断公开许可，也不能借搜索片段补回受限正文 |

[在线使用](https://rag.still-fantasy.com/ui/) · [逐库能力](https://rag.still-fantasy.com/v1/datasets?include_unavailable=true) · [本机开发批次记录](../archive/wiki/GRAYSBY-PROGRESS-2026-12-29.md)

## 接下来的工作

十库新增的 223 条获取方法及其他采集记录仍待内容核准和入库审核，未计入公开数据库。主工作树的[复核记录](wiki/PROGRESS.md)列出原始测试结果和缺失的历史输入。具体缺口见[项目待办](BACKLOG.md)，阶段安排见[版本路线](../ROADMAP.md)。

## 十库的收录范围

| 资料库 | 目录主条 | 本机完整资料可核对的内容 |
|---|---:|---|
| 原版与黄金树幽影 `eldenring` | 3,961 | 数值、路线、自带战技和可装战灰。可区分本体和 DLC |
| 法魂 `convergence` | 5,772 | 已收录的装备配置、获取线索与自带战技。可装战灰的证据不完整 |
| 重回巅峰标准模式 `the-hollow-throne` | 4,301 | 数值、获取线索、自带战技和可装战灰。继承项保留原版证据 |
| 法环重铸 `reforged-guide` | 2,233 | 610 条配有独立物品图标 |
| Graceborne `graceborne-guide` | 253 | 暂无已核对图标 |
| Clever 招式包 `clever-guide` | 115 | 47 条配有独立物品图标 |
| 鬼武者 `onimusha-guide` | 345 | 233 条配有独立物品图标 |
| 褪色燃烧·黄金时代 `golden-age-guide` | 324 | 暂无已核对图标 |
| 法环污染版（ERTE） `erte-guide` | 126 | 暂无已核对图标 |
| 黑夜时代 `age-of-night-guide` | 178 | 32 条配有独立物品图标 |

十库共 **17,608 条**，本机有主图的共 **11,100 条**。三个游戏库 14,034 条，其中 10,178 条有主图。七份[独立图鉴](../guides/MOD-GUIDES.md)收录 3,574 条，其中 922 条配图仅在本机核对。公开图鉴为文字版。中英文合计一次，同一张图对应多个词条时按词条计。缺少记录不能据此断定装备不兼容。

## 生产交付记录

2026-12-30 的[应用更新](../releases/v0.15.0/EXECUTION.md#12-月-30-日应用更新)沿用 v0.15.0 版本号和既有数据挂载。核对当前服务时，在 [main 的部署任务](https://github.com/styleliyu/ElderRingHelper/actions/workflows/deploy.yml?query=branch%3Amain)中确认服务器返回的 `published` 和完整提交号，再查[服务健康状态](https://rag.still-fantasy.com/v1/health)、[十库](https://rag.still-fantasy.com/v1/datasets?include_unavailable=true)与[专题目录](https://rag.still-fantasy.com/v1/reading/collections)。

2026-12-29 的 [v0.15.0 主线部署](https://github.com/styleliyu/ElderRingHelper/actions/runs/52489080767)对应 `030a2f9`，已提供 95 篇原版专题。

2026-12-27 发布的 v0.9.0 更新了程序和网页，沿用 v0.8.0 的十库、模型、索引、图像挂载和反馈目录。按[部署手册](../deployment-linux.md)核对 [GitHub Actions](https://github.com/styleliyu/ElderRingHelper/actions/workflows/deploy.yml) 的部署步骤与服务器的 `result.json`，确认实际运行提交和恢复点。

### 历史记录

- 2026-12-26 上线 [v0.7.0](https://github.com/styleliyu/ElderRingHelper/releases/tag/v0.7.0)。当时的主备组合与资源限制见[七库交付记录](../releases/v0.7.0/EXECUTION.md)、[服务器实测](SERVER-CAPACITY.md)和[视觉检索与容量](../guides/VISUAL-REHEARSAL.md)。菜单图标的核验结果不能用于判断整屏实机截图的识别效果。
- 检索与阅读的核对方法见[条件检索](../guides/SEARCH-CONDITIONS.md)、[问答质量](../guides/ANSWER-QUALITY.md)、[公开页面](../guides/PUBLIC-PAGES.md)与[历史检索指标](../METRICS.md)。旧版结果仅适用于当时的资料和样本。
- 三库阶段见 [v0.3.2 本地治理](../releases/v0.3.2/EXECUTION.md)与 [v0.3.1 发布记录](../archive/releases/v0.3.1/EXECUTION.md)。更早材料见[历史档案索引](../archive/README.md)。

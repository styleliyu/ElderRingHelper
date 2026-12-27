# 当前项目状态

**[v0.9.0 Wiki 阅读版](../releases/v0.9.0/EXECUTION.md)** 沿用十库版本和目录。公开阅读包含跨库切换、词条预览与并读、原版 12 篇双语专题和可用的目录关联。部分词条仅有名称、图片和目录信息。带有本地使用限制的原文、参数、底图、详细获取路线及未核定的图鉴图片均不随此版公开。

[在线使用](https://rag.still-fantasy.com/ui/) · [逐库能力](https://rag.still-fantasy.com/v1/datasets?include_unavailable=true) · [本机体验与数据核对](wiki/PROGRESS.md) · [逐项进度](wiki/CHECKLIST.md)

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

## v0.7.0 历史验证范围与限制

| 范围 | 已验证 | 限制与后续观测 |
|---|---|---|
| 目录与检索 | 当时的三个游戏库、独立原版基线和四份指南共 16 份读取投影，七库均使用混合检索 | 更新时按整包重建并复核构建、映射、版次和摘要 |
| [视觉检索](../guides/VISUAL-REHEARSAL.md) | 三个游戏库启用文字搜图、上传与相似图标，已完成 Linux 容量和真实容器快照恢复 | 仅针对菜单图标，整屏实机场景效果未验证 |
| [条件检索](../guides/SEARCH-CONDITIONS.md)与[问答](../guides/ANSWER-QUALITY.md) | 核对同一配置的数值、同一路线的获取条件及对应证据，区分指南中的已核实关联与阅读入口 | 真实跨库映射须逐项审核。生成式回答另行验收 |
| 网页与[公开页面](../guides/PUBLIC-PAGES.md) | Web 测试 430 项通过，七份站点地图列出 28,559 个网址。隔离实例逐页核对 476 个双语指南页 | 外部搜索引擎的实际收录与引用尚需观察 |

[七库数据交付记录](../releases/v0.7.0/EXECUTION.md)与[检索指标](../METRICS.md)分别记录实现范围和质量限制。更新时按[交接步骤](../HANDOFF.md)和[部署手册](../deployment-linux.md)复核数据、代码、配置、模型和恢复点。

## 生产交付记录

[v0.9.0 源码更新](../releases/v0.9.0/EXECUTION.md)沿用 v0.8.0 十库整包。运行提交与恢复点以 [GitHub Actions](https://github.com/styleliyu/ElderRingHelper/actions/workflows/deploy.yml) 的部署步骤和服务器的 `result.json` 为准。

2026-12-26 上线 [v0.7.0](https://github.com/styleliyu/ElderRingHelper/releases/tag/v0.7.0)。该次发布的主备组合使用同一镜像和七库数据。备用组合关闭视觉入口，保留目录、详情、全文和语义检索。容器内存上限为 1,800 MiB，另有 848 MiB Swap，选择依据见[服务器实测](SERVER-CAPACITY.md)。升级前为 `v0.3.1` / `player-v3`，历史结果见[三库发布记录](../archive/releases/v0.3.1/EXECUTION.md)。

## 历史与后续工作

- [v0.3.2 三库治理](../releases/v0.3.2/EXECUTION.md)记录了 `player-v4` 的本地验证、重回巅峰 31 个占位主条的清理和当时 8 份读取投影的搬迁结果。
- 更早版本见[历史档案索引](../archive/README.md)。后续安排见[版本路线](../ROADMAP.md)与[项目待办](BACKLOG.md)。

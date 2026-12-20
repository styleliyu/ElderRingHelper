# 历史档案

这里索引已结束阶段的产品需求、设计、执行、发布和资料调查。历史记录中的状态和决定适用于对应版本。继续开发从[项目总指导](../PROJECT.md)和[下一版 PRD](../PRD.md)进入。

## 按版本或交付阶段查找

早期历史沿用原阶段编号或交付日期。日期条目用于定位当时的交付记录。

| 版本或阶段 | 要找的范围与记录 |
|---|---|
| v0.2.11 · 2026-12-20 | [本地发布报告](releases/v0.2.11/EXECUTION.md) · [机器摘要](releases/v0.2.11/REPORT.json)（候选 59e5474，报告 5c5603f，未发布） |
| v0.2.10 · 2026-12-20 | [双库质量与性能回归](releases/v0.2.10/EXECUTION.md)（266d39b 至 ebce7e6，新独立 152 题，历史输入缺失，本地未发布） |
| v0.2.9 · 2026-12-19 | [双库检索性能优化](releases/v0.2.9/EXECUTION.md)（对照 `0e24987`、最终受测 `ef5ca26`，本地未发布） |
| v0.2.8 · 2026-12-19 | [双库评测与性能基线](releases/v0.2.8/EXECUTION.md)（质量 `097f96b`、首查 `fe777e7`、扩展与浏览器 `4c57e39`、复核 `e90fa6a`，本地未发布） |
| v0.2.7 · 2026-12-19 | [本地验证与双库输入](releases/v0.2.7/EXECUTION.md)（受测源码 `b8f60fd`，未发布，全量测试未通过） |
| v0.2.6 · 2026-11-28 | [生产交付记录](../project/CURRENT-STATE.md#当前交付)（上次核验应用 `79e7af5`） |
| v0.2.5 · 2026-11-28 | [交付记录](releases/v0.2.5/EXECUTION.md)（已上线，应用 `dfe3f6d`） |
| v0.2.4 · 2026-11-28 | [计划与设计](releases/v0.2.4/PLAN.md)及[交付记录](releases/v0.2.4/EXECUTION.md)（已上线，应用 `9600cb3`） |
| 2026-11-25 · 全站 UI 视觉与导航升级 | [交付记录](releases/2026-11-25-ui/EXECUTION.md)（已合入 `main`，应用 `f8df73b`、`a8e9d7d`，沿用 v0.2.3 资料） |
| v0.2.3 · 2026-11-25 | [计划](releases/v0.2.3/PLAN.md)及[上线记录](releases/v0.2.3/EXECUTION.md)（已上线，应用 `fd57145`） |
| v0.2.2 · 2026-11-25 | [范围查名、方向地点与证据状态](releases/v0.2.2/PLAN.md)（已上线，应用 `b032601`） |
| v0.2.1 · 2026-11-22 | [口语用途检索与重复词条](releases/v0.2.1/PLAN.md)（已上线，应用 `2c42cdf`） |
| v0.2.0 · 2026-11-21 | [全站 UI、收藏与对比、描述检索和资料批次](releases/v0.2.0/PLAN.md)（已上线，应用 `602d42e`） |
| 2026-10-28 · 描述检索与线上优化 | [描述检索、条件组合与结果追加](releases/2026-10-28-search/description-search-20261028/EXECUTION.md)、[排序与运行接续](releases/2026-10-28-search/search-serving-followup-20261028/EXECUTION.md)、[自然条件与用途排序](releases/2026-10-28-search/natural-search-20261028/EXECUTION.md)、[读取加速](releases/2026-10-28-search/search-read-latency-20261028/EXECUTION.md)、[描述排查与页面整理](releases/2026-10-28-search/description-natural-20261028/EXECUTION.md)、[口语修正](releases/2026-10-28-search/description-natural-20261028/FOLLOWUP.md)、[最终描述补丁与发布](releases/2026-10-28-search/description-followup-20261028/EXECUTION.md)（应用 `5f17e31`） |
| 2026-10-27 · 全站页面与分类整理 | [页面、分类、去重设计与交付记录](changes/ui-execution-20261027/EXECUTION.md)，线上组合与恢复记录见 7.7 |
| 2026-10-26 · 法魂导入与网站初版 | [法魂实施记录](changes/convergence-import/IMPLEMENTATION.md)、[初版发布、反馈与首次访问](changes/convergence-import/SEARCH-FEEDBACK-20261026.md) |
| P10 · 玩家侧质量升级 | [设计](changes/p10-player-quality-upgrade/DESIGN.md)、[执行](changes/p10-player-quality-upgrade/EXECUTION.md)、[目录实现](changes/p10-player-quality-upgrade/CATALOG-IMPLEMENTATION.md) |
| P4／P6–P9 · 详情、质量、关系与支线 | [P4 MCP 与详情 UI](changes/p4-mcp-entry-detail-ui/)、[P6 试用反馈](changes/p6-test-feedback-optimization/)、[P7 结构化关系](changes/p7-structured-data-skill-relations/)、[P8 搜索与回答](changes/p8-data-search-answer-optimization/)、[P9 人物与支线](changes/p9-character-questlines/) |
| 初始需求与 P0–P3 · 数据、检索和问答 | [初始需求与设计输入](project/HISTORY-THROUGH-2026-10-12.md#原-design-briefmd2026-09-12-输入包)、[P0 数据模型](project/P0-DATA-MODEL.md)、[P1 冻结基线](project/P1-BASELINE.md)。总设计、执行台账、P2 专题与 P3 报告见下方原址索引。 |

以后结束的开发版本归在 `releases/<版本>/` 下，索引记录版本、日期、状态和可确认的提交。需求、设计、执行原文随该版本查找，同一文件历次修改可以用 Git 历史追溯。

## 按问题查找

| 要追溯什么 | 记录 |
|---|---|
| 法魂 v17、描述检索与资料缺口 | [后续改进](changes/convergence-import/PLAYER-SEARCH-FOLLOWUP.md)、[检索修复](changes/convergence-import/SEARCH-REPAIR-20261026.md) |
| 法魂导入、来源提取与规范接入 | [法魂专题](changes/convergence-import/)、[实施记录](changes/convergence-import/IMPLEMENTATION.md) |
| 强化／质变归组与 NPC 重复 | [强化查重](changes/convergence-import/DUPLICATE-AUDIT.md)、[低成本补全](changes/convergence-import/LOW-COST-COMPLETION.md)、[NPC 整理](changes/convergence-import/NPC-DISPLAY-MERGE.md) |
| 原版目录、装备、获取、敌人与剧情资料 | [P10 专题](changes/p10-player-quality-upgrade/)、[目录实现](changes/p10-player-quality-upgrade/CATALOG-IMPLEMENTATION.md)、[地点与敌人补全](changes/p10-player-quality-upgrade/LOCATION-ENEMY-COMPLETION.md) |
| 首页统一浏览／搜索 | [首页任务](changes/home-search/TASKS.md) |
| 图片来源与交付 | [图片专题](changes/entry-images/) |
| 检索质量、模式清理与人物图分离 | [质量专题](changes/retrieval-quality/)、[清理与分离](changes/dataset-and-character-graph/TASKS.md) |
| 早期系统状态与旧演示 | [截至 2026-10-12 的历史](project/HISTORY-THROUGH-2026-10-12.md)、[旧演示图](architecture/demo-public.png)、[演示退役记录](DEMO-RETIREMENT.md) |
| 历次部署与面板配置操作 | [部署历史](DEPLOYMENT-HISTORY.md) |
| 2026-10-23 目录及缓存整理 | [整理记录](changes/project-maintenance/TASKS.md)；项目外归档位置仍由该记录维护 |

## 因程序引用保留原位的历史文件

旧评测程序和冻结记录通过固定位置查找以下文件，原址同时作为档案入口。

- [早期总设计](../project/DESIGN.md)、[阶段执行台账](../project/EXECUTION.md)、[P3 报告](../evaluation/P3-FINAL.md)。
- [P2.1](../changes/p2-1-hybrid-admission/)、[P2.2](../changes/p2-2-hybrid-recovery/)、[P2.3](../changes/p2-3-hybrid-feasibility/)、[P2.4](../changes/p2-4-hybrid-warm-path/)、[P2.5](../changes/p2-5-hybrid-repair/) 的设计及配套执行记录。

P1 Markdown 基线不属于上述程序固定路径依赖。核对源码、脚本、测试和实验清单后，实际引用的是 `artifacts/rag/p1-4529453fc01e697b/reports/p1-baseline.json` 等评测产物，而不是该 Markdown；原先把它列在这里不准确，现已归档。冻结旧设计／台账正文中的 `docs/project/P1-BASELINE.md` 保留当时路径，其对应内容见上方归档入口，不为移动报告修改历史实验绑定。

跨版本缺口见[总待办](../project/BACKLOG.md)，待实施的跨版本方案见 `docs/plans/`。

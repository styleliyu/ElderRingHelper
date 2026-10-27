# 历史档案

这里保存已结束阶段的独立设计、实施、发布和资料调查。旧文中的“当前”“下一步”“不上线”等只对当时阶段有效；今日情况看[当前状态](../project/CURRENT-STATE.md)，下一步方向看[总待办](../project/BACKLOG.md)。

## 按问题查找

| 要追溯什么 | 记录 |
|---|---|
| 2026-10-28 描述检索、条件组合、结果追加与启动优化 | [执行及发布记录](changes/description-search-20261028/EXECUTION.md) |
| 2026-10-27 页面、分类、整体去重与发布 | [本轮交付](changes/ui-execution-20261027/EXECUTION.md)，最终线上组合及恢复点见 7.7 |
| 最近初版发布、反馈与首次访问 | [2026-10-26 初版](changes/convergence-import/SEARCH-FEEDBACK-20261026.md) |
| 法魂 v17、描述检索与资料缺口 | [后续改进](changes/convergence-import/PLAYER-SEARCH-FOLLOWUP.md)、[检索修复](changes/convergence-import/SEARCH-REPAIR-20261026.md) |
| 法魂导入、来源提取与规范接入 | [法魂专题](changes/convergence-import/)、[实施记录](changes/convergence-import/IMPLEMENTATION.md) |
| 强化／质变归组与 NPC 重复 | [强化查重](changes/convergence-import/DUPLICATE-AUDIT.md)、[低成本补全](changes/convergence-import/LOW-COST-COMPLETION.md)、[NPC 整理](changes/convergence-import/NPC-DISPLAY-MERGE.md) |
| 原版目录、装备、获取、敌人与剧情资料 | [P10 专题](changes/p10-player-quality-upgrade/)、[目录实现](changes/p10-player-quality-upgrade/CATALOG-IMPLEMENTATION.md)、[地点与敌人补全](changes/p10-player-quality-upgrade/LOCATION-ENEMY-COMPLETION.md) |
| 首页统一浏览／搜索 | [首页任务](changes/home-search/TASKS.md) |
| 图片来源与交付 | [图片专题](changes/entry-images/) |
| 检索质量、模式清理与人物图分离 | [质量专题](changes/retrieval-quality/)、[清理与分离](changes/dataset-and-character-graph/TASKS.md) |
| 早期 MCP／详情 UI、结构化关系及支线 | [P4](changes/p4-mcp-entry-detail-ui/)、[P6](changes/p6-test-feedback-optimization/)、[P7](changes/p7-structured-data-skill-relations/)、[P8](changes/p8-data-search-answer-optimization/)、[P9](changes/p9-character-questlines/) |
| 初始设计输入、旧状态与演示图 | [截至 2026-10-12 的历史](project/HISTORY-THROUGH-2026-10-12.md)、[旧演示图](architecture/demo-public.png) |
| 早期 P0 字段、来源与分类规则 | [P0 数据模型](project/P0-DATA-MODEL.md)；阶段数量与旧构建方法不当作今日完整运行说明 |
| 2026-09-14 P1 检索与性能阶段结果 | [P1 冻结基线](project/P1-BASELINE.md)；仅描述当时构建，2026-10-27 已从当前项目文档目录归档 |
| 历次部署与面板配置操作 | [部署历史](DEPLOYMENT-HISTORY.md) |
| 2026-10-23 目录及缓存整理 | [整理记录](changes/project-maintenance/TASKS.md)；项目外归档位置仍由该记录维护 |

## 因程序引用保留原位的历史文件

下列文件仍被旧评测程序或其冻结记录按固定位置使用，清洗没有改动这些依赖或设计正文。它们属于历史资料，不是正在进行的项目计划：

- [早期总设计](../project/DESIGN.md)、[阶段执行台账](../project/EXECUTION.md)、[P3 报告](../evaluation/P3-FINAL.md)。
- [P2.1](../changes/p2-1-hybrid-admission/)、[P2.2](../changes/p2-2-hybrid-recovery/)、[P2.3](../changes/p2-3-hybrid-feasibility/)、[P2.4](../changes/p2-4-hybrid-warm-path/)、[P2.5](../changes/p2-5-hybrid-repair/) 的设计及配套执行记录。

P1 Markdown 基线不属于上述程序固定路径依赖。核对源码、脚本、测试和实验清单后，实际引用的是 `artifacts/rag/p1-4529453fc01e697b/reports/p1-baseline.json` 等评测产物，而不是该 Markdown；原先把它列在这里不准确，现已归档。冻结旧设计／台账正文中的 `docs/project/P1-BASELINE.md` 保留当时路径，其对应内容见上方归档入口，不为移动报告修改历史实验绑定。

档案不继续追加新一轮状态；真实未完成项放在[总待办](../project/BACKLOG.md)，仍有效但未实施的方案放在 `docs/plans/`。单纯重复的讨论摘要已并入执行文档并删除，不另存一份。

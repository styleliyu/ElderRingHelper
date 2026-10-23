# 项目文档导航

当前事实只在当前状态入口汇总；方案与历史证据分别维护。继续开发前先看最新授权边界，再按任务读取直接相关记录，不以旧阶段“下一步”自动启动工作。

## 先读这些

1. [当前项目状态](project/CURRENT-STATE.md)：当前代码/配置、最后发布记录、未完成项和按任务入口。
   当前修正：[首页统一搜索与随机入口](changes/home-search/TASKS.md)，按用户已确认的范围先行原则合并浏览/搜索，不再增加模式标签。
2. [检索质量提升 TASKS](changes/retrieval-quality/TASKS.md)：准入、内容召回、证据链和前列排序的设计、实现及质量/性能对照；[发布记录](changes/retrieval-quality/RELEASE.md) 维护本次整理、CI 和服务器同步。[上一轮 TASKS](changes/dataset-and-character-graph/TASKS.md) 保留 public-demo 清理、人物图分离、范围内召回的设计与验收；[讨论归档](changes/dataset-and-character-graph/DISCUSSION.md)保留决策来源。
3. [原版与 Mod 对照方案](changes/dataset-and-character-graph/DATASETS.md)：基线、继承、身份匹配、字段变化与双向链接；尚未实现。
4. [系统架构](architecture/OVERVIEW.md)：实际模块与数据流。
5. [待办与未完成事项](project/BACKLOG.md)：已确认未实施、已有缺口、暂缓和待核实内容；各专题链接对应 TASKS，不复制任务细节或排期。

## 开发与运行手册

| 任务 | 文档 |
|---|---|
| 本地运行与 Web 入口 | [Web UI](project/P6-UI.md)、[前端说明](../web/README.md) |
| MCP stdio / HTTP | [MCP](project/MCP.md) |
| 详情库构建和配对 | [schema v2 迁移](project/P5-MIGRATION.md) |
| Linux 发布和恢复 | [部署手册](deployment-linux.md)，当前执行与验收见发布记录，历史记录不作为当前主机状态 |
| 数据模型、来源和本地解包 | [P0 模型](P0数据模型.md)、[WitchyBND](WitchyBND使用指南.md) |
| 评测集与实验复现 | [evals 说明](../evals/README.md) |

## 最近完成的专题与剩余证据

这里的记录保存各自执行时的验证，不自动等于今日状态。

- 清单、去重、筛选与内容：[目录实现](changes/p10-player-quality-upgrade/CATALOG-IMPLEMENTATION.md)、[内容补全](changes/p10-player-quality-upgrade/NEXT-CONTENT-EXECUTION.md)。
- 地点与敌人最新补全：[LOCATION-ENEMY-COMPLETION](changes/p10-player-quality-upgrade/LOCATION-ENEMY-COMPLETION.md)；细节按需看 [获取](changes/p10-player-quality-upgrade/P3-DATA-ACCEPTANCE.md)、[装备](changes/p10-player-quality-upgrade/P3-EQUIPMENT.md)、[敌人](changes/p10-player-quality-upgrade/P3-ENEMIES.md)、[Wiki](changes/p10-player-quality-upgrade/P3-WIKI.md)、[关系](changes/p10-player-quality-upgrade/P3-RELATIONS.md)。
- 人物与地图来源调查：[研究记录](changes/p10-player-quality-upgrade/MAP-AND-CHARACTER-RESEARCH.md)。
- 独立私有反馈与玩家进度：[反馈](changes/p10-player-quality-upgrade/P4-FEEDBACK.md)、[玩家辅助](changes/p10-player-quality-upgrade/P4-PLAYER.md)。
- 问答测评的凭据/许可/预算与人工审阅：[模型评测](changes/p10-player-quality-upgrade/P5-MODEL.md)。

## 历史档案（按需追溯）

- [截至 2026-10-12 的合并历史](project/HISTORY-THROUGH-2026-10-12.md)：原 CURRENT-STATE 与初始设计输入包，保留来源、指标和恢复点；根目录输入包只留短跳转，避免打断冻结设计引用。
- [P1–P3 设计](project/DESIGN.md)、[阶段执行](project/EXECUTION.md)、[P1 基线](project/P1-BASELINE.md)、[P3 最终报告](evaluation/P3-FINAL.md)：早期阶段契约和结果，不作为当前启用状态或实施授权。
- `changes/p2-*`：Hybrid 各轮实验；[P4–P6](changes/p4-mcp-entry-detail-ui/EXECUTION.md)、`p6-test-feedback-optimization`、`p7-structured-data-skill-relations`、`p8-data-search-answer-optimization`、`p9-character-questlines`：各阶段设计与证据。
- [P10 原设计](changes/p10-player-quality-upgrade/DESIGN.md)、[阶段台账](changes/p10-player-quality-upgrade/EXECUTION.md)、[总审计](changes/p10-player-quality-upgrade/P6-AUDIT.md)：保留需求追踪和当时未通过门禁；后来的内容发布记录不能倒填为早期全范围通过。
- [旧演示素材说明](../demo/README.md)：public-demo 产品模式已移除，保留的合成素材仅作为测试资产使用。

历史文件保留原相对位置，冻结 DESIGN 原文保持不变，避免打断设计指纹、脚本说明、来源链接与未来问题复现。新增决定写讨论页，实际实施后再更新当前状态与对应专题；不要继续往历史快照追加“本轮最新”。

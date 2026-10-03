# 项目文档导航

文档按用途分为当前状态、架构与评测、阶段设计记录以及数据工具说明。需要了解项目现状时，优先阅读“当前状态”；历史阶段文档用于追溯决策，不代表当前启用配置。

## 当前状态与设计

- [当前项目参数与状态](project/CURRENT-STATE.md)：正式 profile、冻结参数、已完成门禁和待决事项。
- [P10 玩家体验升级与未完成任务](changes/p10-player-quality-upgrade/EXECUTION.md)：本轮搜索/UI、获取、装备、敌人及 Wiki 的实际完成边界；[原反馈追踪](changes/p10-player-quality-upgrade/FEEDBACK.md)。
- [P10 受控真实模型评测](changes/p10-player-quality-upgrade/P5-MODEL.md)：默认dry-run、运行计划/许可/预算、请求恢复与完整答案人工审阅；未运行不计通过。
- [P10 职责整理与总验收](changes/p10-player-quality-upgrade/P6-AUDIT.md)：固定行为对照、22项需求与14项反馈、验证证据和未关闭门禁。
- [系统总体设计](project/DESIGN.md)：检索、证据、回答和降级边界。
- [执行台账](project/EXECUTION.md)：各阶段实现与验证记录。
- [P1 冻结基线](project/P1-BASELINE.md)：正式词法检索基线。
- [P4 MCP 运行说明](project/MCP.md)：stdio/HTTP 接入、开关与回滚。
- [P5 schema v2 迁移说明](project/P5-MIGRATION.md)：详情构建、质量门禁、激活与回滚。
- [P6 Web UI 运行说明](project/P6-UI.md)：Vite 构建、检索/详情/关系/制作/接入页、默认入口与独立回滚。
- [P4–P6 执行台账](changes/p4-mcp-entry-detail-ui/EXECUTION.md)：逐任务完成证据与最终审计。
- [本机测试反馈与详情体验优化方案](changes/p6-test-feedback-optimization/DESIGN.md)：本机测试发现的问题、根因、优先级与验收标准。
- [P7 结构化数据、战技关联与参考数值展示优化方案](changes/p7-structured-data-skill-relations/DESIGN.md)：异常状态检索、武器—战技、生物—掉落物关系及非索引战技数值对照的下一阶段设计。

## 架构与最终评测

- [系统架构](architecture/OVERVIEW.md)：组件关系、运行路径和公开演示边界。
- [P1–P3 最终评测](evaluation/P3-FINAL.md)：最终指标、失败案例和复现方法。

## Hybrid 阶段记录

`changes/` 中每个阶段均包含冻结设计和执行记录：

- `p2-1-hybrid-admission`：结构化证据感知准入。
- `p2-2-hybrid-recovery`：准入修复与验收隔离。
- `p2-3-hybrid-feasibility`：本地 ONNX 可行性恢复。
- `p2-4-hybrid-warm-path`：warm 路径性能优化。
- `p2-5-hybrid-repair`：融合保护、地点召回和关系证据修复。

## 数据与工具

- [P0 数据增强模型](P0数据模型.md)：实体、数值、位置和关系数据边界。
- [WitchyBND 使用指南](WitchyBND使用指南.md)：本地游戏文件解包流程。
- [评测集说明](../evals/README.md)：dev/acceptance 隔离和评测入口。
- [公开演示说明](../demo/README.md)：本地完整模式与发布安全模式。

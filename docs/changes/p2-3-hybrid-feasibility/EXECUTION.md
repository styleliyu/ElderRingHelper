# P2.3 Hybrid 可行性恢复执行台账

- 执行状态：已完成（warm 门禁未通过，无候选结案）
- 设计文档：`DESIGN.md`
- 治理级别：严格、分阶段 fail-closed
- 正式 profile：P1（未改变）
- acceptance：未创建、未读取、未执行，无 receipt
- 最后更新：2026-09-14

## 阶段状态

| 阶段 | 门禁 | 状态 |
|---|---|---|
| F0 | 对账 P2.2 报告、manifest、冻结结论和失败明细 | 已完成 |
| F1 | 两条历史失败 + 两条形态边界 smoke | 已通过 |
| F2 | FP32 数值等价 + 单进程冷启动 `<=1800 ms` | 已通过 |
| F3 | 一个固定候选的一次完整 32 条 dev | 已执行，warm 门禁未通过 |
| F4 | 工作区外 sealed acceptance | 按协议跳过（无候选） |

## 诊断与修复

1. `p2_1-dev-relation-03` 的关系记录同时支持两个端点；原 `SearchService` 把 `form_anchor_ids` 全局应用到关系候选，错误删除拉妮端点。修复后不再把一端的形态边界应用到另一端。
2. `p2_1-dev-theme-01` 的目标实体 `er:weapon:2140000` 具备 `actual_fire_damage` 主题事实；修复后的定向召回与证据补全能将它保留在 Top20。
3. 原 Sentence Transformers 运行时仅导入约需 `5.6 s`，不可能满足冷启动门禁；P2.3 改为仓库外导出的本地 FP32 ONNX 运行时。

## 门禁结果

- F1：四条 smoke 的 Recall@20、证据合规和状态准确率均为 `1.0`，forbidden/boundary 错误均为 `0`。
- F2：四条查询的 FP32 最大绝对误差为 `1.7881393432617188e-07`、最小 cosine 为 `1.0`；单进程 process-to-first 为 `1505.643 ms`，低于 `1800 ms` 门槛。
- F3：32 条 dev 的 Macro MRR 为 `0.86744`、相对 P1 增益 `+0.15621`，Recall@20 为 `1.0`、增益 `+0.07407`；证据合规和状态准确率均为 `1.0`，forbidden/boundary 均为 `0`。
- F3 性能：五次 cold 最差 `1542.826 ms <= 2000 ms`，但 warm p95 为 `146.682 ms > 138.42 ms`。唯一固定候选因此 `eligible=false`，报告状态为 `no_candidate`。
- F4：没有唯一合格候选，按协议不创建或读取 sealed acceptance，正式 profile 保持 P1。

权威报告：

- `artifacts/rag/p1-4529453fc01e697b/reports/p2_3-feasibility-r2.json`
- `artifacts/rag/p1-4529453fc01e697b/reports/p2_3-dev.json`

## 验证与后续

- 关系查询回归、只读仓储证据、ONNX 等价、冷启动阶段覆盖和完整 32 条 dev 均有自动化测试与机器可读报告。
- P2.2 冻结产物保持只读，P2.3 配置保持 `enabled=false`，未引入正式 Hybrid、Reranker 或远程推理。
- 后续性能恢复另立 P2.4 协议，不修改 P2.3 冻结结果；见 [`../p2-4-hybrid-warm-path/EXECUTION.md`](../p2-4-hybrid-warm-path/EXECUTION.md)。

# P1 冻结基线

> 历史阶段报告：最初于 2026-09-14 提交，2026-10-27 从 `docs/project/` 归档到此处。以下数值、限制与复现命令只描述当时的冻结构建，不是当前描述检索、性能或线上能力的结论。当前情况见[当前状态](../../project/CURRENT-STATE.md)，本轮安排见[描述检索执行计划](../releases/2026-10-28-search/description-search-20261028/EXECUTION.md)。本次保留原结果正文，没有重跑旧验收。

P1 已在冻结验收集与不可变构建 `p1-4529453fc01e697b` 上通过阶段门禁。黄金集哈希为 `c803e3bdf03487cce30bfb8cacac197a14f572b0e398ab9a18121b0f85e5a9e1`，任何修改都必须更新 manifest 并重新审核，不能作为 P2 调参手段。

## 验收结果

- 名称 Recall@5：`1.0000`（门槛 0.95）
- 综合 Recall@20：`0.9831`（门槛 0.90）
- Macro MRR：`0.9633`
- 结果行引用覆盖率与业务状态准确率：`1.0000`
- 禁止结果、错误关系、PvP 混入、DLC/身份形态串证据：均为 `0`
- 参考机器首次冷查询：`420.60 ms`；预热 p95：`69.21 ms`
- 两次完整重建的 build ID、语义 manifest、表计数和数据库哈希一致

报告位于 `artifacts/rag/p1-4529453fc01e697b/reports/`，其中 `p1-evaluation.json` 保留 64 条逐查询结果，`p1-performance.json` 记录机器与延迟，`p1-baseline.json` 绑定代码、数据、规则和索引哈希。

## 复现

```powershell
uv sync --locked
uv run pytest -q
uv run elden-rag evaluate --suite evals/p1/acceptance.jsonl --build p1-4529453fc01e697b
```

## 已知限制

P1 仅使用确定性的精确、结构化和 BM25 检索，不包含向量语义召回。展示层会折叠同身份形态，评测在代表结果的同一排名展开其变体。低置信文本共现与正式关系证据保持分离；P1 不生成自然语言答案。

# P1–P3 最终评测与设计审计

> 审计日期：2026-09-15。机器可读逐查询结果由 `uv run elden-rag audit-final` 写入 `artifacts/rag/p1-4529453fc01e697b/reports/`；该目录是可重建的本地证据，不进入 Git。

## 结论

P1–P3 的自动门禁已通过，正式检索 profile 仍为 P1。P2.4 只通过了公开 dev、warm 和 cold 门禁，未执行独立 sealed F5，因此没有启用 Hybrid。P3 的冻结公开验收共 64 条，覆盖直接证据、证据不足、冲突、歧义、无结果、Provider 违规以及检索/生成故障；所有状态、引用和错误阶段门禁通过。

项目没有把真实厂商 SDK 伪装为完成项。最终验收使用确定性离线 Provider，以便在无密钥、无网络环境重现协议和失败语义；真实托管模型的措辞质量与成本评测属于可选后续集成，不是 P1–P3 退出门禁。

## 冻结结果

| 阶段 | 数据/报告绑定 | 结果 | 正式决策 |
|---|---|---|---|
| P1 | build `p1-4529453fc01e697b`；64 条 acceptance | 名称 Recall@5 `1.0000`；综合 Recall@20 `0.9831`；Macro MRR `0.9718`；引用覆盖 `1.0000`；warm p95 `51.53 ms`；cold `478.69 ms` | 通过并作为正式 profile |
| P2 | P2 audited v3；P2.4 dev/performance r2 | 早期 Hybrid 总门禁失败；P2.4 dev MRR 增益 `+0.15621`、Recall@20 增益 `+0.07407`，最差 warm p95 `122.925 ms`、cold `1496.999 ms` | F5 未执行，`enabled=false`，保留 P1 |
| P3 | 64 条 synthetic/public-safe acceptance；fixture build `p3-acceptance-fixture-v1` | 引用覆盖 `1.0000`；无证据陈述 `0`；状态、置信度、检索状态、错误阶段准确率均 `1.0000`；失败 `0/64` | 通过自动门禁，等待项目所有者确认收尾 |

P3 的引用覆盖率只在产生事实 claim 的 28 条案例上计算；其余 36 条验证安全短路、降级和故障分类。28 条成功 claim 均逐条对照了所引 fixture，冲突案例必须同时包含两个版本并使用 `qualified`，未支持 claim 为 `0`。`answer` 与 claims 的确定性对齐也单独通过。

## P3 场景分布

| 场景 | 数量 | 主要门禁 |
|---|---:|---|
| 证据充分 | 18 | 至少一个 claim，引用 exact bundle ID |
| 证据不足 | 10 | Provider 前短路，无事实 claim |
| 证据冲突 | 10 | 同时引用两个版本，整体置信度 qualified |
| 歧义 | 8 | 不把两个候选身份隐式合并 |
| 无结果 | 8 | 返回 no_evidence |
| Provider 违规 | 6 | 伪造引用被拒绝为 generation error |
| Provider/检索故障 | 4 | timeout、格式、disabled 与 retrieval failure 分层 |

## 设计追踪

| 设计 ID | 最终证据 |
|---|---|
| REQ-001 | P1 冻结结果与 public-demo 五类旅程验证名称、主题、地点及多关键词检索 |
| REQ-003 | P1/P3 引用覆盖率、无结果/歧义状态和逐 claim 引用审计 |
| REQ-005 | P2 audited v3 与 P2.4 报告保留逐查询收益、失败和正式 P1 决策 |
| REQ-006 | P3 64 条验收区分检索不足、生成错误、冲突和无证据 |
| REQ-007 | 锁文件、可重建 SQLite、发布扫描与一键最终审计 |
| REQ-008 | CLI/API 共用 SearchService/AnswerRuntime，并有 OpenAPI 契约测试 |
| DEC-001 | P1、P2、P3 分阶段冻结；每阶段都能停止或回退 |
| DEC-009 | pytest 与不固定完整措辞的黄金集共同作为门禁 |
| DEC-011 | local-full/public-demo 双配置、发布清单和敏感内容扫描 |
| INV-006 | 事实 claim 必须引用 exact bundle evidence；丢失时拒绝答案 |
| INV-008 | P1 与 public-demo 投影具备重建和哈希证据 |
| INV-010 | 公开包只含合成短文本，远程/公开边界移除本地路径 |
| IF-006 | public-demo 缺少公开清单时失败，不回退 ELDEN_RAG_DATA_ROOT |

## 失败案例与未采用组件

- 最终审计首次重跑发现冻结关系问句“赛尔维斯与菈妮敌对吗”漏掉指定关系证据：问句语气词阻止关系词清理，且正式关系投影错误排除了已人工整理的 `high + plot_inference` 记录。修复后端点解析正确，推断仍保留 `certainty`、`assertion_type` 与 `inference_note`，P1 的 6 类边界计数恢复为 0；回归测试和最终聚合门禁会阻止该问题再次被指标摘要掩盖。
- 初始 P2 Hybrid 虽有实体排序收益，但证据契约、状态/边界和 Qdrant Local 延迟没有同时通过，所以未进入正式路径。
- P2.1 的 Qdrant Local、P2.2 的 NumPy mmap Python 编码路径和 P2.3 的首版 ONNX warm 路径均留下报告，但没有因“技术栈展示”而强行采用。
- Reranker 没有触发：正式 Hybrid 未准入，且重排无法修复 Top20 miss 或向量过滤瓶颈。
- P2.4 已修复当前公开 dev/performance 问题，但外部 sealed F5 尚未执行；这项缺口不能由本工作区事后补造。
- P3 只证明证据约束协议、错误语义和公开演示可复现，不代表真实托管模型的语言质量、价格、限额或可用性。

## 复现

本地完整审计（要求本机已有声明的 P0 输入与冻结 build）：

```powershell
.\scripts\run_final_audit.ps1
```

如需复用本机已有的 P1/P2 冻结报告而不重跑依赖本地完整数据的 P1 验收：

```powershell
.\scripts\run_final_audit.ps1 -ReuseFrozenStageReports
```

该开关不会把忽略的阶段报告变成公开资产；缺少任一冻结报告时会明确失败。只有公开仓库数据时，可独立验证公开安全的 P3 协议和演示纵向切片：

```powershell
uv run pytest tests/rag/evaluation/test_final_audit.py -k "p3_acceptance" -q
uv run python -m demo.build_public_data
uv run elden-rag audit-release
uv run python -m demo.server --profile public-demo
```

本机已有冻结 build 时，直接运行 `uv run python -m demo.server` 会启动 `local-full` 测试网页；它支持完整索引检索和实体详情，不属于公开发布数据包。

脚本依次检查锁文件、编译、全量 pytest、P1 冻结验收（除非显式跳过）、公开数据重建、发布扫描和最终聚合审计。它不会重跑一次性 P2 acceptance，也不会联网调用答案 Provider。

## 剩余边界

- P2.4 F5 只能由独立保管方在工作区外执行；未通过前正式配置保持 P1。
- 真实厂商 Provider、线上部署、账号系统、高并发和托管模型评测不在 P1–P3 范围。
- P4“构筑/配装推荐”和 P5“碎片文本事件还原”只是候选方向，本阶段没有实现，也不应写成现有能力。

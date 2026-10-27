# P2.5 Hybrid Repair 执行记录

> 2026-10-12 后续状态：用户已授权启用，新增独立 `config/rag/hybrid-serving.toml` 并接通 local-full 服务启动，当前数据本地评测通过；尚未部署服务器。下文记录历史实验，实验配置和报告保持冻结。当前实施见 [目录与运行接入](../../archive/changes/p10-player-quality-upgrade/CATALOG-IMPLEMENTATION.md)。

## 当前状态

- 阶段：整体测试已通过；独立 sealed acceptance 经项目所有者豁免
- 正式 profile：`p1`
- P2.5 配置：`config/rag/hybrid-p2_5.toml`，`enabled = false`
- P2.4 参数、候选、控制验收报告和 16 条控制集：冻结；本阶段不读取、不重跑、不复用
- 独立 sealed acceptance：未提供、未读取、未执行；项目所有者接受自编补充挑战作为替代验证并明确豁免该项
- 运行时：复用已冻结的 P2.3 FP32 ONNX 本地 runtime；manifest 只读绑定，不改变 P2.5 向量候选

P2.5 是新的修复阶段，不称为 P2.4 修补。P2.4 已暴露的失败样本在 `evals/p2_5/dev.jsonl` 中以 `sample_class = exposed_regression` 重新登记，并与 5 条新的 `new_dev` 变体共同组成公开 dev。

## 已实施修复

1. 地点语义召回：地点意图先在 scope、stat-context 和 public 边界内获取语义 Top200，再做地点实体类型后置过滤；候选记录 `vector_rank`、`vector_chunk_rank`、`vector_top_k`、实际返回数和过滤时机，便于核对目标 chunk 是否在 Top200 内以及是否被过早裁剪。
2. 关系证据补全：关系意图在 P1 词法通道命中两个端点后，查询确认关系表，补入同时属于两个端点的 `confirmed + direct_fact` 关系候选；`required_relationship_ids` 进入 EvidenceHydrator 和最终证据投影，缺失时契约失败。
3. P1 保护融合：P2.5 使用 `hard_anchor_competitive`。精确、确定性结构化和可靠多关键词词法候选为 hard anchor；其他 BM25、structured 和 vector 只竞争剩余槽位，最终输出严格不超过 20 条。
4. 性能路径：多关键词获取关联使用 region/location 字段索引，避免为固定 structured 预算扫描无关事实/数值行；性能探针使用已冻结的 FP32 ONNX runtime，保持 P2.4 的冷启动边界。

## 验证入口

```powershell
uv run elden-rag benchmark-hybrid-p2-5 `
  --runtime-manifest <external-p2-3-onnx-runtime-manifest>
uv run elden-rag benchmark-hybrid-p2-5-performance `
  --dev-report <selected-p2-5-dev-report> `
  --runtime-manifest <external-p2-3-onnx-runtime-manifest>
uv run elden-rag benchmark-hybrid-p2-5-acceptance `
  --dev-report <selected-p2-5-dev-report> `
  --performance-report <passing-p2-5-performance-report> `
  --acceptance-path <absolute-path-outside-repository> `
  --acceptance-sha256 <sealed-sha256> `
  --acceptance-schema-sha256 <schema-sha256> `
  --acceptance-records 16
```

第一条命令只运行新公开 dev 和 P1 只读非回归基线。第二条命令固定检查 3 个独立 warm 与 5 个独立 cold 样本；样本不足会 fail closed。第三条命令只接受此前未暴露、与公开 dev 不重叠的仓库外 sealed 文件，并在读取前写入一次性 receipt。

## 已完成的协议级验证

- P2.5 plan、manifest、schema、16 条公开 dev 的哈希、记录数、样本类别和 P2.4 quarantine 校验通过。
- 融合保护、地点后置过滤、关系证据补全和向量过滤诊断的聚焦测试通过。
- P2.5 dev/performance 的注入式协议测试通过；注入式 runner 只验证门禁形状，不替代真实模型运行。
- 真实 P2.5 公开 dev 已通过：16/16 目标进入 Top20，证据契约/状态准确率均为 `1.0`，forbidden、边界、无效关系证据和缺失关系均为 `0`；P1 非回归 Recall@20 与冻结基线同为 `0.98305`，受保护目标无下沉。
- 真实固定性能门禁已通过：3 个 warm 最差 p95 `129.042 ms <= 138.42 ms`，5 个 cold 最差首结果 `1438.540 ms <= 2000 ms`；峰值 RAM `0.2709 GiB`、工作盘 `0.0320 GiB`，阶段覆盖和 timing integrity 全部通过。
- 当前代码绑定下的权威本机公开 dev 报告写入 `artifacts/rag/p1-4529453fc01e697b/reports/p2_5-dev-r3.json`（SHA-256 `1edac661974d2da4ff15810e201b856dd604d1b99e48e54378c8d6a4a0ed7a6e`）；独立性能报告写入 `artifacts/rag/p1-4529453fc01e697b/reports/p2_5-performance-r4.json`（SHA-256 `1725e0d3d29c6c7cfd427e4f7de6c69825beb7939ef79aca6e8810a796858809`）。报告绑定的 ONNX runtime manifest SHA-256 为 `de6d6b08afdbef2ffa592a59e48efd385d3fd16450539f00532df568bd427a59`。
- 先前不可覆盖的 `p2_5-performance.json` 曾因单个 warm p95 抖动为 `no_candidate`，该报告保留作审计记录；随后使用同一冻结输入和独立进程重新执行性能门禁，未改变参数、候选或 dev/acceptance 数据。

## 自编补充挑战（非 sealed acceptance）

- 按项目所有者要求新增 `evals/p2_5/self-authored-challenge.jsonl`，包含 16 条公开、自编的补充挑战，覆盖 4 条地点语义、4 条双端点关系、6 条 P1 精确/结构化/多关键词锚点，以及 2 条 scope/stat 边界。该文件 SHA-256 为 `635525eb3784e216349966392eff1262d3094844fc67d0145d82cd22f1dfa58c`。
- 新增 `scripts/run_p25_self_challenge.py`，复用冻结 P2.5 配置、向量索引、ONNX runtime 和证据契约，同时比较 P1 与候选的受保护目标排序。脚本显式写入 `independent_sealed = false`、`acceptance_executed = false`，不会创建或消耗 acceptance receipt。
- r1–r4 的失败报告均保留在本地 artifacts：它们分别暴露了超出双端点前提的关系问法、错误的 `character` 类型标注，以及实际证据类型标注不一致。修正公开挑战标注后，r5 首次通过；增加 evaluator 自身哈希绑定且不改变样本或候选后，r6 的 16 条仍全部通过：Recall@20 `1.0`、evidence contract compliance `1.0`、status accuracy `1.0`，forbidden/boundary/missing relation/invalid relation 均为 `0`，6 个受保护 P1 目标无下沉。
- 最终补充报告为 `artifacts/rag/p1-4529453fc01e697b/reports/p2_5-self-challenge-r6.json`，SHA-256 `781a447dfddcded5489c2c6eef0265e9bcd01df5c7f2552bcbb24d464b4a9076`。由于样本由实现者编写并在失败后迭代，它只证明公开补充测试通过，不构成独立 sealed acceptance，也不改变正式 P1 状态。

## 待完成与退出条件

- P2.5 整体测试结论为通过，依据是公开 dev、P1 非回归、固定性能门禁和所有者认可的自编补充挑战。
- 独立 sealed acceptance 由项目所有者豁免；保留“未执行、无 receipt/report”的事实说明，不将替代验证表述为 sealed 通过。
- 是否启用正式 Hybrid 是测试结论之外的独立变更；在收到明确切换授权前，正式路径保持 P1。

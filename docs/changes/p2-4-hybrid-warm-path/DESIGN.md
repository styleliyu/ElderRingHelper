# P2.4 Hybrid warm 路径优化

- 文档状态：待批准实施
- 设计标识：ELDEN-RAG-P24-001
- 设计类型：变更
- 上游结论：P2.3 唯一候选除 warm p95 外全部通过，正式检索仍为 P1
- 最后更新：2026-09-14

## 1. 审核摘要

P2.4 只解决 P2.3 已确认的 warm 尾延迟，不更换 Embedding、向量后端、融合参数或评测数据。P2.3 的 32 条 dev 中，候选 warm p95 为 `146.68 ms`，比预登记上限 `138.42 ms` 高 `8.26 ms`；两条最慢查询分别为 `151.17 ms` 和 `146.68 ms`，但向量通道只占约 `12.87 ms` 和 `19.50 ms`。

这两条记录的分层名称虽然是 `exact_name_alias`，实际挑战类型是 `semantic_entity_description`：用户没有输入实体名称，而是用事件、能力和描述寻找实体。因此 P2.4 不采用“精确名称命中后跳过向量”的错误优化假设，也不减少语义召回能力。首个且唯一候选是让证据补全和最终响应投影共享同一批只读证据物化结果，消除同一请求内的重复读取；在行为不变的前提下，以分阶段计时证明收益。

## 2. 已确认事实

- P2.3 F3 报告 SHA-256 为 `764ff82104ec33ac6b8e304c73e2b2b57e0865ff026bc44a11d224ea075499f6`，状态为 `no_candidate`，不得覆盖或重跑。
- P2.3 候选 Macro MRR 增益 `+0.15621`、Recall@20 增益 `+0.07407`；证据合规 `1.0`，forbidden、boundary 和状态错误均为 `0`。
- 五个独立冷进程最差 `1542.83 ms`，峰值 RAM `0.2472 GiB`，工作磁盘 `0.1203 GiB`，均已通过门禁。
- 当前向量后端是只读 NumPy mmap sidecar；Qdrant Local 自 P2.2 起不是正式候选，P2.4 不恢复或重新比较 Qdrant。
- `SearchService` 在融合后调用 `EvidenceHydrator` 批量读取、校验证据，随后为最终结果投影再次调用 `get_evidence_many`。两次操作需要相同证据行，但当前 `HydrationResult` 只返回 Evidence ID，不返回已读取的证据行。
- P2.3 报告只记录向量通道计时，没有把 planner、词法/结构化召回、融合、hydration、folding 和 projection 分开；在修改行为前必须先补足这些可观察性。
- P2 计划记录 P1 warm p95 为 `69.21 ms`，据此冻结 `138.42 ms`；当前 `p1-performance.json` 记录 `50.5976 ms`。该来源差异必须显式报告，不能在看到 P2.3 结果后选择更宽松阈值。

## 3. 目标与成功标准

| ID | 目标 | 可观察成功标准 |
|---|---|---|
| REQ-001 | 建立无敏感文本的 warm 分阶段计时。 | 每条 dev 查询记录 planner、P1 channels、vector、fusion、hydration、folding/pagination、projection 和 total；各阶段之和与 total 的差额有界且可解释。 |
| REQ-002 | 消除证据补全与响应投影的同请求重复读取。 | Hydrator 返回本次已经校验的只读证据映射；projection 复用它，不再次读取同一 Evidence ID。 |
| REQ-003 | 保持完整检索和证据语义。 | 与冻结 P2.3 候选逐查询对比：状态、排序实体 ID、分数、Evidence ID、关系、边界与降级语义完全一致；浮点序列化差异除外。 |
| REQ-004 | 在稳定协议下通过 warm 门禁。 | 三个独立 warm 进程全部满足固定 p95 标准 `<=138.42 ms`；报告最差值，不以三次均值掩盖失败。 |
| REQ-005 | 保持 P2.3 已通过的联合门禁。 | Macro MRR 或 Recall@20 增益至少 `+0.03`，证据合规和状态准确率 `1.0`，forbidden/boundary 为 `0`；五个 cold 均 `<=2000 ms`，RAM `<=8 GiB`、工作盘 `<=6 GiB`。 |
| REQ-006 | 保持评测与 sealed acceptance 隔离。 | 只使用公开 dev、合成夹具和已保存 P2.3 逐查询结果；唯一候选通过前不创建、读取或执行 P2.4 acceptance。 |

`138.42 ms` 在 P2.4 中作为当前参考机器与冻结协议的独立固定标准，而不是根据 P1 的不同历史观测动态重算。P1 同机结果只作为诊断对照，不参与 P2.4 合格判定；原始浮点计时直接与 `138.42` 比较，展示时的小数位不代表测量置信精度。

## 4. 范围与非目标

### 4.1 范围内

- 为现有搜索调用增加低开销、可关闭的阶段计时。
- 扩展 `HydrationResult`，让证据校验和响应投影共享本请求内的证据映射。
- 保留按排名、候选和契约执行的严格 Evidence Hydration；证据不足仍 fail-closed。
- 使用一个固定候选执行定向等价验证、完整 dev、三进程 warm 和五进程 cold。
- 生成新的 P2.4 计划、配置、报告与代码/数据/runtime 绑定，不覆盖 P2.3 产物。

### 4.2 非目标

- 不修改 P0/P1/P2/P2.1/P2.2/P2.3 的冻结数据、计划、报告、manifest 或 acceptance。
- 不重跑 P2.3 F3，不把 P2.4 结果写回 P2.3 报告。
- 不调整 `rrf_k=60`、`fetch_k=20`、`vector_search_k=200`、`output_k=20`，不扫描参数。
- 不更换 BGE 模型、ONNX FP32 runtime、tokenizer、pooling、normalization 或 NumPy 向量 sidecar。
- 不恢复 Qdrant，不增加 Reranker，不引入常驻服务、线程池或新的生产依赖。
- 不通过减少 Evidence 数量、放松证据类型、跳过边界检查、缓存跨 build 结果或改变查询顺序获得表面加速。
- 不修改正式 `config/rag/hybrid.toml` 或 public-demo，不提前启用 Hybrid。

## 5. 方案设计

### 5.1 分阶段计时

计时属于诊断信息，不参与排名。默认业务响应可以关闭详细阶段字段；评测配置显式开启，并只记录阶段名称、毫秒数、候选数量、批次数与缓存命中数，不记录完整问题、证据文本或本机绝对路径。

```text
total
  ├─ planning
  ├─ p1_retrieval
  │    ├─ exact
  │    ├─ structured
  │    └─ bm25
  ├─ vector
  │    ├─ embedding
  │    └─ store_search
  ├─ fusion
  ├─ evidence_hydration
  │    ├─ entity_prefetch
  │    ├─ supplemental_id_prefetch
  │    └─ evidence_materialization_and_validation
  ├─ folding_and_pagination
  └─ response_projection
```

计时器必须使用 `time.perf_counter()`，不得改变调用顺序。`unattributed_ms = total - sum(top_level_stages)` 必须记录；若绝对值超过 total 的 5%，F1 计时完整性失败。

### 5.2 单次证据物化

当前逻辑保持不变：融合产生候选，Hydrator 根据意图生成 Evidence Contract，批量补充实体拥有的证据，读取证据行并校验类型、来源、实体归属、内容范围、数值语境和 confirmed 关系。

P2.4 的唯一行为保持型变更是：

1. `HydrationResult` 增加只读 `evidence_rows_by_id`，只包含本次实际加载且通过基础解析的证据行。
2. `SearchService` 在 hydration 后构造最终输出时，优先从该映射投影；只有 P1、禁用 hydration 或映射确实缺失的路径才调用仓储读取。
3. 映射不改变候选 Evidence ID，也不把无效证据升级为有效证据；最终投影仍执行实体归属和公开范围检查。
4. 映射生命周期限定为单次请求，不进入全局缓存，不跨 build、profile 或用户请求共享。
5. 若复用映射导致任一逐查询实体、Evidence ID、状态或边界差异，候选立即失败并回退原实现。

### 5.3 停止条件

P2.4 只允许上述一个候选。F1 分阶段计时若证明重复证据读取在最慢两条查询中合计不足 `10 ms`，则当前假设没有足够余量，停止实施并记录 `hypothesis_rejected`；不得在同一协议内临时替换为跳过向量、裁剪候选或其他优化。

候选通过行为等价但三次 warm 中任何一次超过门槛，结果为 `no_candidate`；不得追加第四次测量覆盖失败。冷启动、资源或联合质量失败时同样停止。

## 6. 阶段与门禁

```text
F0 冻结输入与性能基线来源审计
  -> F1 无行为变化的阶段计时与 H1 可行性判断
    -> F2 单次证据物化实现 + 单元/逐查询等价测试
      -> F3 一个固定候选的一次完整 dev 质量评估
        -> F4 三个独立 warm + 五个独立 cold 联合性能门禁
          -> F5 工作区外 sealed acceptance（仅唯一候选）
```

### F0 — 绑定与对账

- 绑定 P2.3 design、plan、F1/F2 报告、F3 报告、代码、配置、P2.2 vector manifest 和外部 ONNX runtime manifest 的 SHA-256。
- 同时记录 `69.21 ms` 文档值与 `50.5976 ms` 报告值作为历史审计信息；P2.4 不使用任一数值重新推导门槛。
- 创建新的 P2.4 machine-readable plan；计划一旦进入 F1 后冻结。

### F1 — 诊断探针

- 只在公开 dev 上运行，不读取 acceptance。
- 必须覆盖 P2.3 最慢的 `p2_1-dev-exact-01`、`p2_1-dev-exact-02`，以及关系、主题、边界各至少一条代表查询。
- 使用原 P2.3 行为；不得把 instrumentation 运行当作候选性能通过证据。
- H1 只有在两条最慢查询的重复证据读取/投影阶段可解释时间均值合计至少 `10 ms` 时才进入 F2。

### F2 — 实现与等价

- 单元测试证明同一 Evidence ID 在 Hybrid 请求内不被重复仓储读取。
- 使用冻结 32 条 dev 做逐字段等价比较，不计算候选选择指标；任何实体、顺序、分数、Evidence ID、状态或边界差异均失败。
- 计时关闭时，正式 P1 响应 schema 和行为不变。

### F3 — 单候选 dev

- 固定一次完整 32 条 dev 质量运行，不扫描参数，不根据失败查询追加规则。
- 必须满足 REQ-003 与 REQ-005 的全部质量、证据、边界和状态门禁，才进入性能阶段。

### F4 — 稳定性能

- 三个全新进程分别完成 service 构造、固定预热和 32 条 dev warm 测量；可同时运行匹配 P1 对照用于诊断，但不得用它动态改变门槛，执行顺序须按计划固定并在报告中声明。
- 三个候选 warm p95 必须全部 `<=138.42 ms`。
- 另起五个全新进程测量 process-start-to-first-result，每次 `<=2000 ms`；阶段覆盖和资源字段不得缺失。
- 只要一个样本失败，F4 失败；不使用平均值替代逐样本硬门禁。

### F5 — sealed acceptance

- 只有 F3/F4 共同锁定唯一候选后，才允许由独立保管方提供 P2.4 专属 sealed metadata。
- acceptance 路径、SHA-256、schema SHA-256、记录数、候选选择、vector/runtime manifest 与代码绑定必须在读取查询前校验。
- 先原子创建 receipt，再执行唯一一次最终门禁；已有 receipt 或输出时拒绝运行。
- acceptance 失败继续保持 P1，不返回 dev 调参，也不重复验收。

## 7. 影响组件

| 组件 | 预期变化 |
|---|---|
| `src/elden_rag/application/search_service.py` | 增加阶段计时边界；复用 Hydrator 返回的证据映射。 |
| `src/elden_rag/retrieval/evidence_hydrator.py` | `HydrationResult` 返回单请求只读证据映射及细分诊断。 |
| `src/elden_rag/storage/repository.py` | 只增加可验证的批量调用计数或测试替身支持，不改变事实查询语义。 |
| `src/elden_rag/evaluation/` | 新增 P2.4 诊断、等价、dev 和独立进程性能评估。 |
| `config/rag/hybrid-p2_4.toml` | 复制并绑定 P2.3 固定参数，保持 `enabled=false`。 |
| `evals/p2_4/` | 保存计划、schema、公开 dev 引用和外部 acceptance 元数据契约；不保存真实 acceptance。 |
| `tests/rag/` | 阶段计时、单次读取、输出等价、回退与 fail-closed 回归测试。 |

P2.3 的源码可以继续被通用实现复用，但 P2.3 报告及代码绑定保持历史不变；P2.4 报告必须记录自己的完整代码哈希。

## 8. 风险与缓解

| 风险 | 影响 | 缓解与停止规则 |
|---|---|---|
| 计时本身增加延迟 | 候选看似更慢或测量失真 | 使用低开销单调时钟；记录 instrumentation on/off 差值；超过 `2 ms` 或 total 的 2% 时先修正计时。 |
| 复用证据映射绕过最终检查 | 返回不属于实体或越界证据 | 最终投影继续校验实体归属、公开范围和 Evidence Contract；逐字段等价为硬门禁。 |
| 只优化 dev 查询顺序产生缓存收益 | 新进程或真实请求不稳定 | 映射仅单请求有效；三次独立 warm 进程逐次判定，不依赖跨查询缓存作为正确性条件。 |
| 8 ms 差距属于系统噪声 | 单次通过不可重复 | 三次 warm 全部通过，报告每次 p95 和最慢查询，不追加样本覆盖失败。 |
| H1 实际节省不足 | 继续微调造成无边界迭代 | F1 要求至少 `10 ms` 可解释预算；不足即停止，不在同一协议更换候选。 |
| P1 历史性能观测不一致 | 容易误把门槛解释为精确推导值 | 固定使用用户确认的 `138.42 ms` 治理标准；新报告列出历史观测和同机 P1 仅作诊断，不重新推导门槛。 |
| 向量后端规模越界 | NumPy 在未来数据量/并发下退化 | P2.4 只覆盖当前约 1.4 万向量；规模变化另行比较服务化后端，不恢复 Qdrant 作为默认假设。 |

## 9. 验证矩阵

| 需求 | 自动验证 | 报告证据 |
|---|---|---|
| REQ-001 | 阶段名称、非负时间、总和差额与关闭开销测试 | F1 per-query stage timings |
| REQ-002 | 仓储 spy 断言 Hybrid 请求内 Evidence ID 单次批量读取 | F2 call-count diagnostics |
| REQ-003 | 32 条逐字段 golden diff、P1 回退契约 | F2 equivalence report |
| REQ-004 | 三个独立 warm 进程逐样本检查 | F4 warm samples |
| REQ-005 | 全量 dev 指标、五进程 cold、RAM/磁盘 | F3/F4 gate report |
| REQ-006 | acceptance 缺失/伪造/重复 receipt 合成测试 | F5 preflight tests；真实 F5 仅在获授权后 |

实施完成前至少运行：相关单元与协议测试、`uv run pytest -q`、`uv run python -m compileall -q src tests/rag`、`uv lock --check`、配置解析与不可覆盖报告测试。

## 10. 批准边界

- 本文只批准后可进入 F0/F1；F1 证明 H1 有足够预算后才允许实现 F2。
- 不授权创建、读取或执行真实 P2.4 acceptance。
- 不授权发布、部署、启用 Hybrid 正式 profile 或删除 Qdrant 历史实现。
- 若 P2.4 失败，正式 profile 继续为 P1；若通过 F3/F4，也仅获得准备外部 sealed metadata 的资格。

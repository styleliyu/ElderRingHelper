# P2.2 Hybrid 准入修复与验收隔离

- 文档状态：已批准（已实施）
- 设计标识：ELDEN-RAG-P22-001
- 设计类型：变更
- 设计对象：`elderring` 仓库的实体/形态解析、Hybrid 融合、证据补全、单机检索性能与 P2.2 准入协议
- 输入包状态：已确认
- 执行文档：`EXECUTION.md`
- 最后更新：2026-09-14

## 1. 审核摘要

- 用户可见变化：显式查询某个形态时不再混入同身份的其他形态；语义命中的地点等候选可以进入 Top20；满足正确性、证据与性能门禁后才启用 Hybrid。
- 当前到目标：修正 P2.1 把完整 BM25 排名整体保护在 Vector 之前的融合语义，增加形态感知锚点与折叠约束，把逐实体证据查询和逐行过滤改成有界批量/预计算路径，并以全新密封 acceptance 重新准入。
- 影响范围：`QueryPlanner`、Exact/Structured/BM25/Vector 候选语义、`HybridEngine`、展示折叠、Evidence Hydrator、只读 Repository、NumPy 向量后端、Embedding 启动路径、P2.2 benchmark/config/eval manifest、正式 profile 与冻结报告。
- 主要取舍：P2.2 明确作为 Hybrid 修复版本，不实现此前路线图候选的 Reranker；保留原始 2 秒冷启动硬门禁，必要时以可选 ONNX/INT8 本地运行时换取启动性能，但任何质量或协议漂移都必须重建版本化向量并重新走 dev。
- 审核重点：请确认“只有显式 Exact/Structured/确认关系是硬锚点，BM25 与 Vector 竞争”“P2.1 acceptance 视为已暴露且永久停用”“P2.2 acceptance 文件不进入工作区或常规测试”“进程启动到首个结果仍需不高于 2 秒”四项契约。

## 2. 目标、范围与成功标准

### 2.1 需求与成功标准

| ID | 目标行为或质量要求 | 可观察成功标准 |
|---|---|---|
| REQ-001 | 识别长句中的显式实体/形态锚点，并在明确形态查询中保持形态边界。 | “蕾娜形态”等开发回归查询只返回被点名形态，不把同一 `identity_id` 的其他形态展开为结果；普通身份查询仍可按既有规则折叠展示。 |
| REQ-002 | Hybrid 只硬保护可证明的精确或结构化事实锚点，让 BM25、Vector 与非硬结构化候选进入确定性竞争。 | Vector-only 的正确地点候选能按融合分数进入 Top20；Exact、显式结构化过滤和确认关系不被纯语义候选越级；`fetch_k`/`rrf_k` 无效时参数被删除而不是形成伪实验。 |
| REQ-003 | 证据补全保持严格契约，同时把请求内读取限制为有界批量。 | P2.1 dev 适用正例的证据契约通过率为 100%，悬空/跨实体/scope/关系错误为 0；Hydrator 不再对每个候选调用 `chunks_for_entity` 和逐条 `get_evidence`。 |
| REQ-004 | 在冻结 P1 build 上满足正式 Hybrid 的单机 CPU 性能与资源门禁。 | 参考机器完整 warm 查询 p95 不高于 `138.42 ms`，进程启动到首个搜索结果不高于 `2000 ms`，峰值 RAM 与工作磁盘不超过 P2.1 协议上限；报告同时给出 `startup_to_ready`、`first_query_after_ready` 和分阶段耗时。 |
| REQ-005 | 修复 benchmark，使 dev 候选锁定前即验证冷启动、资源和参数敏感性。 | dev 资格计算同时检查质量、证据、状态、边界、warm p95、真实 cold、峰值 RAM、磁盘；报告中的冷启动覆盖 Repository、模型、向量后端、`SearchService` 和首个请求全过程。 |
| REQ-006 | 建立与实现和常规测试隔离的全新 P2.2 acceptance。 | 工作区只保存 schema、数量、分层与 SHA-256；真实 acceptance 由工作区外路径注入，常规测试只用合成 fixture；候选锁定后仅允许一次读取和一次不可覆盖输出。 |
| REQ-007 | P2.2 失败时保持 P1，成功时原子启用且完整可回滚。 | 任一 dev/acceptance 门禁失败均不改变正式 profile；通过时配置、代码、模型/向量、数据和报告 hash 一次性绑定；关闭或损坏 Hybrid 能恢复冻结 P1 行为。 |
| REQ-008 | 保持业务接口、数据边界与可选依赖兼容。 | 现有 CLI/API 必填字段不变；`public-demo` 不加载本地模型、向量或完整语料；P0/P1/P2/P2.1 文件和报告字节不变；Reranker 与远程 Qdrant 保持关闭。 |

### 2.2 范围与非目标

- 范围内：长句内别名/形态锚点解析；形态感知折叠；分层候选准入；BM25/Vector 确定性融合；批量证据读取；NumPy 过滤索引；Structured 只读索引；本地模型离线启动与可选 ONNX/INT8 对照；P2.2 dev/acceptance 协议；一次性正式准入和冻结。
- 范围外：P3 生成式答案、UI、P0/P1 数据修订、重新海选 Embedding、远程推理、远程 Qdrant、并发服务架构、覆盖任何既有报告或 acceptance。
- 非目标：用 Reranker 掩盖漏召或延迟；为通过门禁放宽证据/边界/性能阈值；让所有 Structured 候选永久占据 BM25/Vector 之前；把评测标注传入运行时。

### 2.3 治理与约束

- 治理级别：严格；原因是变更同时影响实体边界、正式排序、性能准入和盲验可信度。
- 版本定位：P2.2 是 Hybrid 准入修复版本，取代此前“P2.2 仅作为 Reranker 候选”的路线图命名；Reranker 仍需在 Hybrid 准入后另立独立变更。
- P1 build `p1-4529453fc01e697b`、P1/P2/P2.1 eval、报告、manifest 和正式 P1 profile只读；P2.2 使用全新目录、协议版本和输出文件名。
- 当前工作树为已有脏状态；实施不得清理、重置或覆盖无关改动。
- 模型、工具、缓存和临时产物继续位于 `D:\Tools` 或 `artifacts/rag/{build_id}/p2_2/`；基础 P1 安装不强制引入模型运行时。
- P2.2 可以以“仍无合格候选、正式保持 P1”正确结案；不得为了按期启用而弱化联合门禁。

### 2.4 实施结论（2026-09-14）

- P2.2 的形态锚点、分层 Hybrid 准入、批量证据补全、NumPy 过滤索引、本地-only Embedding 启动路径、dev/acceptance 隔离协议、冻结与 CLI 已按本设计实现。
- 开发集命令已在冻结 P1 build 上执行 32 条公开 dev 查询；由于未提供版本匹配的 P2.2 NumPy 向量 manifest，运行时按协议记录 `p2_2_vector_manifest_not_provided`，未启动候选 cold 测量，也未锁定候选。
- 本次结果为“无合格候选、保持 P1”：正式 `config/rag/hybrid.toml` 仍关闭，P2.2 acceptance 未提供、未读取，receipt 未创建；P2.2 final report/manifest 已冻结该结论。
- 因此，本次交付完成的是 P2.2 修复实现与 fail-closed 结案，不宣称正式启用 Hybrid，也不把 warm 基线耗时解释为候选性能通过。

## 3. 证据与问题定义

### 3.1 当前行为与证据

- FACT-001：P2.1 已按 fail-closed 结案，24 个 dev 候选中 `eligible_count=0`、`selection.selected=null`，正式配置仍为 P1；证据：`artifacts/rag/p1-4529453fc01e697b/reports/p2_1-dev.json`、`docs/changes/p2-1-hybrid-admission/EXECUTION.md`。
- FACT-002：代表 NumPy 候选的 MRR 为 `0.6824514991`、Recall@20 为 `0.9629629630`，质量增益路径通过，但证据契约仅 `0.9629629630`、forbidden hits 为 `2`、boundary errors 为 `2`、warm p95 为 `421.4445 ms`；证据：`p2_1-dev.json` 的首个 NumPy candidate。
- FACT-003：`fuse_protected_candidates` 先融合配置中的全部 protected channels，再把 vector-only 实体追加到完整 P1 候选之后；当前配置把 `exact`、`structured`、`bm25` 都列为 protected，因此 BM25 Top20 已满时 Vector 无法进入 Top20；证据：`src/elden_rag/retrieval/hybrid.py::fuse_protected_candidates`、`config/rag/hybrid-p2_1.toml`。
- FACT-004：地点查询 `p2_1-dev-location-01` 的目标 `er:place:640016` 在直接 NumPy Vector 中位列第 8，但不在 BM25 Top20，最终 Hybrid 仍漏召；该实体有有效 location evidence；证据：P2.1 dev 逐查询报告与 2026-09-14 只读诊断。
- FACT-005：Exact 仅把完整 `normalized_query` 交给别名匹配，长句中的“蕾娜”不能形成显式形态锚点；随后 `fold_candidates` 按共享 `identity_id` 折叠，评测又展开所有 variant，导致 `er:npc:110600` 与 `er:npc:110610` 互相成为 forbidden sibling；证据：`src/elden_rag/retrieval/exact.py::ExactRetriever.retrieve`、`src/elden_rag/retrieval/folding.py::fold_candidates`、`src/elden_rag/evaluation/acceptance.py::ranked_entity_ids`。
- FACT-006：Hydrator 对每个候选调用 `chunks_for_entity(limit=10000)`，再逐 Evidence 调用 `get_evidence`；`SearchService` 对 main 与 weak 全部候选补证。代表查询剖析中 50 个候选产生 50 次 chunk 查询，补证约占完整查询的七成；证据：`src/elden_rag/retrieval/evidence_hydrator.py::hydrate/_supplemental_ids`、`src/elden_rag/application/search_service.py::SearchService.search` 与 2026-09-14 cProfile。
- FACT-007：NumPy 后端每次查询在 Python 中遍历全部 13,988 个 payload 后再做矩阵切片点积；Structured 每次查询遍历全部 facts/acquisitions/stats；证据：`src/elden_rag/storage/vector_store.py::NumpyVectorQueryStore.search`、`src/elden_rag/retrieval/structured.py::StructuredRetriever.retrieve`。
- FACT-008：干净进程探针记录 Repository 打开约 `61 ms`、模型加载约 `9545 ms`、NumPy store 打开校验约 `208 ms`、SearchService 初始化约 `220 ms`、首查询约 `513 ms`，进程到首结果约 `10.55 s`；现有 benchmark 却以 `setup_ms + max(query)` 近似 cold，且 dev eligibility 不检查 cold；证据：`src/elden_rag/evaluation/p21_benchmark.py::_benchmark_backend/_quality_eligibility` 与 2026-09-14 冷启动探针。
- FACT-009：`SentenceTransformerEmbeddingAdapter` 构造 `SentenceTransformer` 时未传入 `local_files_only=True`；干净进程探针出现 Hugging Face Hub 未认证访问警告；证据：`src/elden_rag/retrieval/embedding.py::SentenceTransformerEmbeddingAdapter.__init__` 与 2026-09-14 冷启动探针。
- FACT-010：P2.1 的常规协议测试直接读取真实 `evals/p2_1/acceptance.jsonl`，因此即使正式 benchmark 未执行，该集合也不再满足严格盲验；证据：`tests/rag/evaluation/test_p2_1_protocol.py` 第 40、92、106 行。

### 3.2 目标行为与代表场景

- 正常：用户查询“盖利德腐败沼泽南端的水岸对应哪里”时，BM25 与 Vector 进入同一竞争池，Vector 可把有 location evidence 的“艾奥尼亚沼泽（南岸）”送入 Top20。
- 正常：用户查询“本体里的蕾娜形态人物记录”时，Planner 产生显式 form anchor；该形态保留硬优先级，同身份的“菈妮魔女形态”不被折叠展开或借用证据。
- 正常：普通“菈妮”身份查询没有显式 form anchor 时，继续允许安全身份折叠并展示形态变体。
- 边界：短别名、重叠别名和同长度歧义不凭子串强行选定单一实体；无法证明为显式锚点时降为竞争候选并保留歧义状态。
- 失败：任何向量模型、侧车、ONNX runtime、批量证据读取或完整性校验失败时，整次请求原子回退 P1，不返回半融合结果。
- 失败：dev 没有候选满足全部门禁时，不打开 P2.2 acceptance；acceptance 失败时不调参、不重跑并保持 P1。

### 3.3 推断、待验证项与基线

- 基线：Git 提交 `374801972258a321235d861b60276e7ce71fdb8a`；工作树为已有脏状态；冻结 build 为 `p1-4529453fc01e697b`；证据日期 2026-09-14。
- INFER-001：将“硬事实锚点”和“召回竞争候选”显式分层，可同时保留 Exact/Structured 安全性并恢复 Vector 的 TopK 增量价值；依据：地点目标已在 Vector rank 8，但被完整 BM25 保护顺序挡在 Top20 外。
- INFER-002：对不可变 28.6 MB 向量矩阵预计算过滤 mask/row IDs，并按过滤密度选择全矩阵点积后屏蔽或过滤行点积，可消除当前 Python payload 全扫描的大部分成本；依据：当前 Vector store 的主要固定开销在逐 payload 匹配。
- INFER-003：批量读取候选 Evidence、按排名分批补证并缓存不可变 build 的契约结果，可把 Hydrator 从主瓶颈降到延迟预算内；依据：现有代表查询约七成耗时来自 N+1 SQLite 读取。
- VERIFY-001：长句别名解析的最短长度、重叠优先级与同长度歧义规则不会扩大误锚点；验证边界：仅使用 P1/P2.1 dev、合成反例和新增 P2.2 dev regression，不读取 P2.2 acceptance。
- VERIFY-002：分层融合在所有既有 P1 查询上保持硬锚点/状态/边界非回归，并让 `fetch_k`、`rrf_k` 或保留的其他参数产生可解释影响；验证边界：无影响参数直接删除，不继续扩大搜索空间。
- VERIFY-003：批量 Hydrator、Structured 索引和 NumPy mask 优化与优化前逐项结果确定性一致；验证边界：固定请求集合、候选/证据 ID、排序和过滤全量对账。
- VERIFY-004：本地-only SentenceTransformer、ONNX FP32 与可选 INT8 的模型加载、首查询、warm p95、向量相似度和 Top20 质量；验证边界：只比较这三条预登记路径，质量或协议不等价时不得选择。
- VERIFY-005：参考机器在重复干净进程中能否稳定满足真实 cold `<=2000 ms`；验证边界：至少 5 次独立进程，报告每次分段与最差值，不以常驻预热冒充 cold。

## 4. 设计契约

### 4.1 架构、组件与影响边界

```mermaid
flowchart LR
    Q[SearchRequest] --> P[QueryPlanner + Mention Resolver]
    P --> E[Exact / Form anchors]
    P --> S[Structured / Confirmed relation]
    P --> B[BM25]
    P --> V[Guarded Vector]
    E --> C{Candidate class}
    S --> C
    B --> C
    V --> C
    C --> H[Hard anchors]
    C --> R[Competitive pool]
    H --> F[Tiered deterministic fusion]
    R --> F
    F --> Y[Bounded batch Evidence Hydrator]
    Y --> D[Form-aware fold / page / response]
```

- `QueryPlanner` 继续负责意图和过滤，新增内部 mention/form anchor 结果；不改变外部 `SearchRequest`。
- Exact/Structured 候选必须携带可审计的锚点原因。只有完整或嵌入式显式实体/形态命中、满足请求过滤的 Structured 事实、确认关系可成为 hard anchor。
- `HybridEngine` 先稳定排序 hard anchors，再对 BM25、Vector 与非硬 Structured 候选做确定性融合；同实体聚合证据和通道诊断，竞争池可以占据剩余 TopK。
- Evidence Hydrator 按融合顺序以有界批次补证，Repository 提供批量实体/证据读取；只有补足 `output_k` 或达到配置上限才停止。
- NumPy/Structured 的性能索引是与 build 绑定的可重建派生状态；Embedding runtime 为可选本地依赖，所有网络访问关闭。
- 保持不变：P0/P1 schema 和事实数据、P1 搜索独立路径、CLI/API 必填响应、数据 scope、旧评测/报告、Reranker 关闭状态。

### 4.2 设计决定

| ID | 决定与理由 | 映射需求 | 现有/更简单方案为何不足 | 成本与回滚 |
|---|---|---|---|---|
| DEC-001 | 增加确定性的 Mention Resolver：在规范化查询中做最长别名匹配，保留同长度歧义，并区分 entity、identity、form anchor；短别名只有完整查询或有明确上下文时才提升为锚点。 | REQ-001 | 只匹配完整查询漏掉长句中的显式形态；任意子串命中又会产生大量误锚点。 | Planner 增加内部字段和索引；关闭 resolver 即恢复现有 Exact 行为。 |
| DEC-002 | 显式 form anchor 禁止跨 `form_id` 折叠，并抑制同 identity 的未点名 sibling；无 form anchor 时保留既有安全折叠。 | REQ-001、REQ-003 | 仅改变评测展开会掩盖真实用户结果；全局禁止身份折叠会回归普通身份查询。 | 折叠需要接收 QueryPlan 上下文；回滚为旧折叠函数与 P1 path。 |
| DEC-003 | 候选分为 `hard_anchor`、`competitive`、`weak`。只有显式 Exact/Structured/确认关系进入 hard；BM25、Vector 和非硬 Structured 在剩余位置按版本化确定性 RRF 竞争。 | REQ-002、REQ-007 | 把 BM25 整体保护会让 Vector 永远不能改善已满 TopK；四路无差别融合会让语义噪声推翻明确事实。 | 引入候选分类和新配置 schema；关闭 Hybrid 原子回退 P1。 |
| DEC-004 | 参数搜索只保留经敏感性测试会改变候选或排序的维度；等价配置折叠为一个，并在报告中记录等价签名。 | REQ-002、REQ-005 | 当前 24 个配置按后端分别产生相同排名签名，参数枚举没有实验意义。 | 减少表面搜索空间；如未来算法变化可通过新协议重新登记参数。 |
| DEC-005 | Repository 增加批量 `chunks_for_entities`/结构化行读取，Hydrator 使用 `get_evidence_many`，按排名分批补证，并使用 build-scoped 有界缓存；任何缓存项都必须经过当前 scope/contract 复核。 | REQ-003、REQ-004 | 调整单条 SQL 或缩小每实体 limit 仍保留 N+1；一次性补全部候选会浪费 I/O 与内存。 | 增加批量接口和缓存上限；关闭缓存仍可运行，回滚不影响事实数据。 |
| DEC-006 | NumPy store 在打开或构建时生成 entity type/content scope/stat/public 的不可变 mask/row index，查询按过滤密度选择全矩阵点积后 mask 或过滤行点积；Structured 建立等价的不可变查找索引。 | REQ-004 | 当前每次 Python 扫描 payload/fact/stat/acquisition，固定成本无法靠 RRF 参数消除。 | 增加少量 RAM 与初始化成本；索引可删除重建，语义对账失败即回滚逐行实现。 |
| DEC-007 | benchmark 以独立子进程测量 `process_start_to_first_result`，并另记 `startup_to_ready`、`first_query_after_ready`、warm p50/p95、各通道/融合/补证/投影耗时、峰值 RSS 和工作磁盘；dev eligibility 使用全部联合门禁。 | REQ-004、REQ-005 | `setup_ms + max(query)` 既不是真实首查询，也漏掉 Service 初始化；只在 acceptance 检查 cold 会浪费盲验。 | benchmark 更慢且需进程协调；属于评测工具，不影响 P1 运行。 |
| DEC-008 | Embedding 默认 `local_files_only=True`；在当前 runtime 无法过 cold 时，只对当前冻结模型预登记 ONNX FP32/INT8 本地 CPU 路径。输出不等价则重建 P2.2 版本化文档向量并重走 dev，禁止只替换 query encoder。 | REQ-004、REQ-008 | 常驻预热不能满足真实进程 cold；静默替换 query encoder 会破坏向量空间协议。 | 可能新增可选 `onnxruntime` 依赖和派生向量；移除可选组与 P2.2 向量即可回滚。 |
| DEC-009 | P2.2 复用已公开的 P2.1 dev 作为已知缺陷/调优集，另建工作区外的全新 acceptance；仓库测试只验证 schema 与合成 fixture，不读取真实 acceptance。 | REQ-005、REQ-006 | 重用 P2.1 acceptance 已失去盲验；把新文件放回常规测试路径会重复同一泄漏。 | 需要独立保管与一次性交接；无密封文件时只能停在 dev 结案。 |
| DEC-010 | P2.2 只推进 NumPy 本地后端为准入候选，扁平 Qdrant 保留历史对照且不进入正式候选；Reranker、远程服务不参与。 | REQ-004、REQ-008 | Qdrant Local 当前完整路径明显慢于 NumPy；继续同时优化两个后端扩大范围且不解决已定位主瓶颈。 | 暂不保留后端竞赛；未来有独立规模/并发需求时另立变更。 |

### 4.3 不变量

| ID | 不可破坏的行为或规则 | 验证方式 |
|---|---|---|
| INV-001 | Hybrid 关闭、不可用或任一阶段异常时，同一请求原子返回冻结 P1 结果，不混入部分 P2.2 候选。 | 禁用、缺模型、坏 manifest、坏 sidecar、超时和异常注入。 |
| INV-002 | 显式实体/形态、显式结构化过滤、确认关系、内容 scope 和 PvE/PvP 约束优先于语义相似度。 | 锚点/边界矩阵和 forbidden regression。 |
| INV-003 | 同 identity 不等于同 form；显式 form 查询不展示、计分或借用未点名 sibling 的结果和证据。 | `er:npc:110600`/`er:npc:110610` 双向回归与证据归属审计。 |
| INV-004 | 每个用户可见事实绑定当前实体、正确类型、有效来源和请求 scope；缺证事实不返回。 | Evidence contract、悬空/跨实体/关系/scope 反例。 |
| INV-005 | 评测 required/forbidden/expected 数据不进入 Planner、融合、Hydrator、缓存键或生产报告诊断。 | 依赖扫描、接口检查与合成 fixture。 |
| INV-006 | P2.2 acceptance 在候选锁定前对实现不可见，真实文件不在工作区/常规测试路径；只能读取一次且输出不可覆盖。 | 文件访问审计、外部路径门禁、独占收据、重复调用拒绝。 |
| INV-007 | P0/P1/P2/P2.1 数据、acceptance、报告和 manifest 字节不变；所有新派生产物路径版本化并绑定 build/hash。 | 变更前后 SHA-256 清单和工作树审计。 |
| INV-008 | 优化不得改变过滤、候选、排序、证据或 tie-break 语义，除本设计明确改变的 form 与 Hybrid 竞争规则。 | 优化前后黄金/合成对账及稳定排序测试。 |
| INV-009 | `public-demo`、日志和可提交报告不包含完整专有文本、本机私有路径、模型向量或外部 acceptance 内容。 | profile 隔离、日志快照和发布扫描。 |

### 4.4 接口与兼容契约

| ID | 接口、输入/输出、失败语义与兼容要求 |
|---|---|
| IF-001 | `SearchService.search(SearchRequest) -> SearchResponse` 与现有 CLI/API 必填字段不变；P2.2 只增加可选诊断字段和内部依赖，正式 profile 未准入前默认关闭。 |
| IF-002 | `QueryPlan` 可新增只读内部字段 `entity_anchor_ids`、`identity_anchor_ids`、`form_anchor_ids`、`anchor_confidence` 与匹配原因；字段不得接收评测期望值，歧义必须显式表示。 |
| IF-003 | Hybrid 输入候选携带 `admission_class` 与可审计原因；输出先按 hard anchor 稳定顺序，再按 competitive 融合分数与稳定 ID 排序，同实体通道/证据去重。 |
| IF-004 | Repository 批量接口接受稳定、去重且有上限的 entity/evidence IDs，返回按 ID 可索引结果；Hydrator 按 `build_id + entity_id + contract + scope` 缓存，失败不得退化为无限单条查询。 |
| IF-005 | P2.2 benchmark 报告必须区分真实 `process_start_to_first_result_ms`、`startup_to_ready_ms`、`first_query_after_ready_ms` 和 warm 分位数，并记录阶段、进程、机器与 hash；缺任一硬门禁字段即候选不合格。 |
| IF-006 | acceptance runner 通过显式工作区外路径读取套件，先核对预登记 hash/count/schema 与候选锁定 hash，再原子创建 receipt；任何不匹配、已有 receipt 或输出存在都在加载模型/执行查询前拒绝。 |

### 4.5 数据、迁移与回滚契约

| ID | 所有权、状态转换、迁移顺序、兼容窗口与回滚条件 |
|---|---|
| MIG-001 | 新增 `evals/p2_2/` 的 schema、experiment plan、公开 dev 引用 manifest 和 acceptance 密封元数据；真实 acceptance 文件由用户/独立保管方置于工作区外，不提交、不进入测试发现范围。 |
| MIG-002 | 新配置使用 `config/rag/hybrid-p2_2.toml` 和新 schema/version；P2.1 配置保持只读。正式配置只在单次 acceptance 全部通过后原子切换，否则继续 `enabled=false`。 |
| MIG-003 | 新 mask、Structured index、ONNX 模型/向量与报告写入 `artifacts/rag/p1-4529453fc01e697b/p2_2/` 或 `D:\Tools` 的版本化位置，manifest 绑定源 build、模型 revision、runtime、dtype、向量和代码 hash。 |
| MIG-004 | P2.2 acceptance receipt、report、decision 和 final manifest 使用新的固定不可覆盖文件名；回滚只切回 P1 配置并停用/删除可重建 P2.2 派生索引，不修改事实数据或历史产物。 |

### 4.6 可观测性、运维与安全边界

- 每次 dev 报告记录 mention 命中、候选分类、各通道 rank、融合贡献、补证批次数/读取行数/cache 命中、过滤路径、分阶段延迟、资源、降级码和全部契约计数。
- 生产诊断只暴露稳定码、耗时和非敏感 hash；不记录完整 Evidence 文本、查询向量、工作区外 acceptance 路径或内容。
- Embedding runtime 禁止联网；模型 revision 和本地文件 hash 必须在打开前校验。新增 ONNX runtime 只进入可选 Hybrid 安装组。
- 本变更不涉及：数据库写入权限、用户账户、外部消息、云资源和线上部署；所有运行仍为单机只读检索。

## 5. 失败、风险与恢复

| 风险或失败模式 | 影响/触发条件 | 缓解、降级、恢复或人工门禁 | 关联 ID |
|---|---|---|---|
| 子串 resolver 把短词误判为实体锚点 | 错误实体获得硬优先级 | 最长匹配、短词限制、同长度歧义保留、反例集；不确定时降为 competitive | REQ-001、DEC-001、INV-002 |
| form 抑制误伤普通身份查询 | 用户看不到合法形态 | 仅在明确 `form_anchor_ids` 时启用，普通身份查询保持旧折叠并做双向回归 | DEC-002、INV-003 |
| hard anchor 定义过宽再次挤满 TopK | Vector 仍无增量价值 | 候选必须携带可验证 hard 原因；非显式 Structured 进入竞争池；地点 rank 回归为门禁 | REQ-002、DEC-003 |
| 批量/缓存优化造成证据串用 | 返回跨实体或跨 scope 证据 | 缓存键绑定 build/entity/contract/scope，响应前复核；异常原子回退 P1 | REQ-003、DEC-005、INV-004 |
| mask/索引优化改变排序或过滤 | 边界回归或结果漂移 | 优化前后全量对账、稳定 tie-break、sidecar hash；不一致即拒绝打开 | DEC-006、INV-008 |
| ONNX/INT8 与原向量空间不等价 | 质量下降或混用协议 | 预登记相似度/TopK 对账；任何输出漂移都重建成套向量并用新 manifest 走 dev | DEC-008、MIG-003 |
| 真实 cold 仍超过 2 秒 | 无法正式准入 | 保持 P1；不得用服务常驻或拆分指标改写硬门禁，后续另立性能协议 | REQ-004、DEC-007 |
| 新 acceptance 泄漏或被测试读取 | 最终泛化结论失效 | 工作区外保管、常规测试用 synthetic fixture、访问审计；泄漏即作废并生成新协议版本 | REQ-006、DEC-009、INV-006 |
| 参考机抖动导致性能误判 | 错误选择/拒绝候选 | 固定电源/进程条件，至少 5 个 cold 进程与多轮 warm，报告原始样本和最差值 | REQ-004、VERIFY-005 |
| 脏工作区与任务修改重叠 | 用户改动被覆盖 | 每任务限定路径、开始/结束 diff 审计；发现同文件未知改动时停止并人工确认 | INV-007 |

## 6. 交付阶段

| 阶段 | 稳定成果 | 依赖/进入条件 | 退出门禁 | 设计追踪 |
|---|---|---|---|---|
| P1 | P2.2 协议、公开 dev 基线、合成协议测试与工作区外 acceptance 保管契约冻结。 | 本设计获批并获得实施授权 | schema/manifest/hash/外部路径/独占收据设计通过；常规测试无法读取真实 acceptance；旧产物 hash 不变 | REQ-005、REQ-006、DEC-009、INV-005、INV-006、MIG-001 |
| P2 | 形态锚点、形态感知折叠和分层 Hybrid 融合形成正确、可解释的 TopK。 | P1 协议冻结 | P2.1 dev 证据/状态 100%，forbidden/boundary 为 0，地点目标进入 Top20，P1 硬锚点与禁用路径不回归 | REQ-001、REQ-002、DEC-001、DEC-002、DEC-003、INV-001、INV-003 |
| P3 | 批量证据、预计算过滤/Structured 索引、本地模型运行时与真实 benchmark 达到联合 dev 门禁并锁定唯一候选。 | P2 正确性门禁通过 | dev 质量增益、证据、状态、边界、warm/cold、RAM/磁盘全部通过；配置和全部依赖 hash 锁定 | REQ-003、REQ-004、REQ-005、DEC-005、DEC-006、DEC-007、DEC-008 |
| P4 | 工作区外密封 acceptance 执行一次，形成启用 Hybrid 或保持 P1 的原子决定。 | P3 唯一候选已锁定且真实 acceptance receipt 不存在 | 联合门禁与 P1 非回归完成；receipt/report/decision 不可覆盖；配置状态与决定一致 | REQ-006、REQ-007、INV-006、IF-006、MIG-002、MIG-004 |
| P5 | P2.2 结果、回滚证据、最终 manifest、运行文档和设计审计冻结。 | P4 决定完成，或 P3 无候选按协议终止 | 全量测试、hash、public-demo、P1 fallback、依赖与工作树审计通过；Reranker 仍未引入 | REQ-007、REQ-008、INV-007、INV-009、MIG-003、MIG-004 |

## 7. 验证策略

### 7.1 任务级反馈

- Mention/form：最长匹配、短词、重叠、同长度歧义、identity/form 双向回归；固定验证 `er:npc:110600` 与 `er:npc:110610`。
- Fusion：hard/competitive 分类、稳定 RRF、Vector-only Top20、参数等价折叠、禁用/异常回退和稳定 tie-break。
- Evidence：批量接口上限、读取次数、契约类型/来源/归属/scope、缓存隔离和排名分批停止条件。
- Performance：NumPy mask 与逐行参考 TopK 对账、Structured 索引等价、embedding local-only、ONNX/INT8 parity 与子进程 cold schema。
- Protocol：真实 acceptance 路径不可被 pytest fixture 默认发现；hash/count/schema、候选锁定、receipt 先占位和拒绝覆盖。

### 7.2 阶段门禁

- P1：只用 synthetic acceptance fixture 验证协议；检查 P2.1 acceptance 没有进入 P2.2 输入；旧资产 hash 保持不变。
- P2：运行 P1/P2.1 dev、锚点/边界/证据回归和 API/CLI 契约；正确性未归零前不开始性能选择。
- P3：同机重复 warm 与至少 5 个全新进程 cold；完整路径 warm p95 `<=138.42 ms`、每次 process-to-first `<=2000 ms`，资源和质量同时合格后锁定候选。
- P4：核验外部 acceptance hash 后只执行一次；Macro MRR 或 Recall@20 相对同次 P1 提升至少 `0.03`，证据/状态 100%，forbidden/boundary 为 0，P1 冻结指标不下降，性能与资源通过。
- P5：`uv run pytest -q`、`uv lock --check`、`uv sync --dry-run`、`uv run python -m compileall -q src tests/rag`、manifest 复核、P1 回退、public-demo 与工作树审计。

### 7.3 最终审查

- 逐项核对 REQ/DEC/INV/IF/MIG 的实现与证据，确认没有把推断写成已通过事实。
- 检查 P2.2 是否真正改变了竞争排名而非只改诊断，Known-failure 地点和形态查询是否由根因修复。
- 检查 cold 定义、原始样本、机器环境、模型/向量协议与资源字段完整，禁止用预热或遗漏初始化冒充通过。
- 检查真实 acceptance 未出现在仓库、测试、日志或报告明细，且没有 acceptance 后调参/重跑。
- 检查旧 P1/P2/P2.1 字节不变、正式 profile 与 decision 一致、Reranker/远程服务未进入范围。

## 8. 批准

- 批准人：用户（本次“依照实际文档完成 P2.2”实施请求）
- 批准状态：已批准
- 批准范围：P2.2 Hybrid 修复实现、dev-only 门禁、无候选时的 P1 保留结案与文档冻结；正式 acceptance 仍须满足本设计的工作区外一次性门禁。
- 残余风险：当前没有版本匹配的 P2.2 向量 manifest，故真实 cold、RAM、磁盘和候选质量联合门禁尚未对 P2.2 候选执行；后续若要正式启用，必须提供新的匹配向量 manifest 和工作区外密封 acceptance，并重新按本协议运行。

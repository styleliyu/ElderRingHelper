# P2.1 结构化证据感知 Hybrid 准入执行台账

- 执行状态：已完成（Hybrid 未准入，正式 profile 保持 P1）
- 设计文档：`DESIGN.md`
- 设计契约指纹：`41f5697cef95764173130b887deabc9ab0ee1b39525acc03f54a539b01efbbe0`
- 治理级别：严格
- 最后更新：2026-09-14

## 1. 执行快照

- 当前阶段：P5（未准入结案）
- 当前任务单：P5-T1
- 下一任务单：无
- 阻塞项：P3 dev 联合门禁未通过；按一次性验收策略不执行 P2.1 acceptance，正式路径保持 P1。
- 最近完成：P2.1 dev 真实对比、失败回退结论、关系转述修复和最终回归验证
- 最近验证：24 个 dev 候选均完成运行；NumPy/Qdrant manifest、代码、测试、锁文件和默认 P1 配置已复核

## 2. 阶段门禁

| 阶段 | 稳定成果 | 进入条件 | 退出门禁 | 状态 |
|---|---|---|---|---|
| P1 | P2.1 新开发/验收资产和一次性协议冻结 | 设计已批准、契约已绑定且 P1-T1 获授权 | schema、分布、去重、哈希、覆盖保护通过；实现代码和旧评测未变 | 已完成 |
| P2 | P1 受保护的 Hybrid 编排、证据补全和回退完成且默认关闭 | P1 完成 | 四通道/guards/evidence/fallback/API 兼容测试通过；P1 非回归 | 已完成 |
| P3 | 两种本地向量后端完成 dev 对比并锁定唯一方案 | P2 完成 | 过滤与 TopK 对账、资源报告、dev 联合门禁和选择冻结通过 | 已执行，门禁未通过 |
| P4 | 锁定方案完成一次性 P2.1 准入并形成正式 profile 决定 | P3 完成 | 联合质量、性能、P1 非回归、收据和配置原子性通过 | 按协议未执行 |
| P5 | 最终冻结、回滚文档与 Reranker 后续结论完成 | P4 完成 | 全量验证、manifest、公开隔离、设计漂移和工作树审计通过 | 未准入结案 |

## 3. 任务单

### P1-T1 — 冻结 P2.1 评测输入与准入协议

- 状态：已完成
- 用户结果：在接触实现和调参前获得一套未揭晓、不可重复使用且覆盖证据/边界/性能的新 P2.1 门禁。
- 范围：新增 `evals/p2_1/` schema、32 条 dev、16 条 acceptance、manifest、experiment plan 和验证测试；不修改检索代码、P1/P2 评测文件或历史报告。
- 依赖：无
- 设计引用：REQ-004、REQ-005、DEC-005、DEC-006、INV-004、INV-005、IF-004、MIG-001
- 最小上下文包：
  - 基线：提交 `374801972258a321235d861b60276e7ce71fdb8a`、现有脏工作树、冻结 build `p1-4529453fc01e697b`。
  - 必读代码与证据：`schemas/rag/p2-golden-set.schema.json`、`evals/p2/manifest.json`、`evals/p2/experiment-plan.yaml`、`src/elden_rag/evaluation/hybrid_benchmark.py::_load_suite` 与 `_reserve_acceptance_run`、`tests/rag/evaluation/test_hybrid_benchmark.py`。
  - 按需读取条件：发现 schema 无法表达证据契约时只读取 `src/elden_rag/evaluation/p2_evidence.py::evaluate_evidence_contract`；去重冲突时只读取对应 eval manifest/JSONL 的 query 与 equivalence_group 字段。
  - 禁止扩大：不得读取旧 P2 acceptance 的逐查询结果来撰写新答案，不得修改 P1/P2 数据、P1 排名、Chunk 或运行代码。
- 影响组件：`evals/p2_1/`、`schemas/rag/p2_1-golden-set.schema.json`、评测资产验证测试、`evals/README.md` 的 P2.1 协议段落。
- 实施约束：八个业务分层各 4 dev/2 acceptance；挑战覆盖语义实体、隐式属性、地点语境、关系转述、多概念、负语义和 scope 边界；acceptance 在后续任务中不可读、不可覆盖，输出路径和收据规则预先固定。
- 验收标准：
  - 48 条记录全部通过 schema，分布与数量准确。
  - 规范化查询和 equivalence_group 在 P2.1 dev/acceptance 间不交叉，并与 P1/P2 集合无复用。
  - 每条正例声明可执行的证据类型、最少数量、来源和边界要求；负例声明状态与禁止结果。
  - manifest 绑定文件、schema、P1 build、旧评测只读 hash 和一次性 policy。
- 最小验证：只运行 P2.1 schema/manifest/去重/覆盖保护测试；检查旧 P1/P2 文件 SHA-256 未变。
- 阶段收尾验证：评测协议审计通过；确认冻结输入未被实现改动覆盖且 acceptance 未执行。
- 完成证据：`tests/rag/evaluation/test_p2_1_protocol.py` 通过；32/16 数据、八层分布、schema、规范化查询去重和冻结 manifest hash 均通过，P1/P2 历史资产保持只读。
- 阻塞原因：无

### P2-T1 — 接入 P1 受保护的四通道 Hybrid 编排

- 状态：已完成
- 用户结果：启用实验 Hybrid 时，Vector 只增加语义候选，精确、结构化和确认关系结果仍保持可靠优先级。
- 范围：扩展 Hybrid 配置/引擎和 `SearchService` 可选注入；保留默认关闭；不做证据补全、向量后端更换或正式启用。
- 依赖：P1-T1
- 设计引用：REQ-001、REQ-008、DEC-001、DEC-003、INV-001、INV-002、IF-001、MIG-002
- 最小上下文包：
  - 基线：P1 完成工作树与冻结的 P2.1 协议。
  - 必读代码与证据：`src/elden_rag/application/search_service.py::SearchService.search`、`src/elden_rag/retrieval/fusion.py::fuse_candidates`、`src/elden_rag/retrieval/hybrid.py::HybridEngine` 与 `HybridConfig`、`src/elden_rag/retrieval/planner.py` 的 QueryPlan 输出、`config/rag/hybrid.toml`。
  - 按需读取条件：只有候选字段不兼容时读取 `src/elden_rag/retrieval/base.py::Candidate`；关系优先级不明确时读取 `_formal_relation_candidates` 和现有关系测试。
  - 禁止扩大：不读 P2.1 acceptance，不改 P1 ranking、Chunk、Repository schema、API 响应必填字段或 Reranker。
- 影响组件：`src/elden_rag/application/search_service.py`、`src/elden_rag/retrieval/hybrid.py`、版本化 Hybrid v2 实验配置、对应 retrieval/application 测试。
- 实施约束：Exact/Structured/confirmed relation 为保护层；Vector 只在 guards 允许时参与；禁用路径调用原 P1 fusion；新配置不覆盖当前 P2 历史配置。
- 验收标准：
  - 四通道实体可确定性合并，精确/结构化/确认关系不会被纯向量越级。
  - 空、歧义、精确高置信、显式 PvP 和禁止 scope 请求不执行 Vector。
  - Hybrid 关闭时逐查询结果与原 P1 一致，基础启动不加载模型/Qdrant。
- 最小验证：Hybrid 配置、四通道融合、guards 和禁用回退聚焦测试。
- 阶段收尾验证：等待 P2-T3 合并执行 P1 dev/acceptance 非回归与 API 契约检查。
- 完成证据：`tests/rag/retrieval/test_p21_admission.py`、`tests/rag/retrieval/test_query_planner.py` 和 `tests/rag/evaluation/test_p21_benchmark.py` 通过；protected incremental admission、Vector guards、默认关闭和完整 P1 fallback 已接入。
- 阻塞原因：无

### P2-T2 — 按查询意图补齐并验证证据

- 状态：已完成（实现完成；dev 质量门禁仍有一项未达标）
- 用户结果：语义召回到正确实体后，用户得到的是对应问题类型的真实证据，而不是任意命中片段。
- 范围：实现 Evidence Hydrator、证据契约推导、批量只读查询和缺证处理；不读取黄金集标注，不改变事实数据。
- 依赖：P2-T1
- 设计引用：REQ-002、REQ-005、DEC-002、INV-003、INV-004、IF-003
- 最小上下文包：
  - 基线：P2-T1 四通道候选及现有 P1 Repository。
  - 必读代码与证据：`src/elden_rag/application/search_service.py::_project_result`、`src/elden_rag/retrieval/structured.py::StructuredRetriever`、`src/elden_rag/domain/evidence.py`、Repository 的 evidence/fact/acquisition/stat/relation 读取接口、`src/elden_rag/evaluation/p2_evidence.py::evaluate_evidence_contract`。
  - 按需读取条件：出现 N+1 延迟时只检查 Repository 批量读取能力；证据类型映射缺失时只读取对应 schema 和构建映射。
  - 禁止扩大：不把 `required_entity_ids`、acceptance record 或评测期望值传入运行时，不新增推断事实，不改 P0/P1 数据。
- 影响组件：`src/elden_rag/retrieval/` 下证据补全组件、`SearchService` 融合后阶段、Repository 只读查询（仅在缺少批量接口时）、证据测试。
- 实施约束：按 QueryPlan 推导证据类型；优先保留通道已有合格证据，再按实体/意图有界补齐；逐项验证 entity/source/scope/confirmed relation；事实型缺证结果退出主结果或明确降级。
- 验收标准：
  - acquisition/stat/relationship/text/theme 等代表意图返回正确类型和最少数量证据。
  - 跨实体、悬空来源、PvP 混入、未确认关系和借用评测标注均被拒绝。
  - P2.1 dev 所有适用 evidence contracts 通过，旧 P1 展示语义不回归。
- 最小验证：Hydrator 类型/来源/归属/scope/关系单元测试和 P2.1 dev 离线证据审计。
- 阶段收尾验证：等待 P2-T3 完成四通道端到端和性能基线。
- 完成证据：`src/elden_rag/retrieval/evidence_hydrator.py` 与 `src/elden_rag/storage/repository.py` 已接入只读证据补水；真实 dev 候选的适用证据合同通过率为 `26/27=0.962963`，唯一失败为地点正例未进入 Top20，并非放宽证据校验。
- 阻塞原因：P3 联合门禁要求质量错误为零，后续不通过时保持 P1。

### P2-T3 — 完成故障回退、诊断与兼容门禁

- 状态：已完成
- 用户结果：向量能力缺失或损坏时搜索仍可靠返回 P1，并明确告诉运行者发生了降级。
- 范围：模型/索引/侧车故障回退、诊断字段、健康状态、公开 profile 隔离和阶段回归；不做后端性能选择。
- 依赖：P2-T2
- 设计引用：REQ-001、REQ-008、DEC-003、DEC-008、INV-001、INV-007、INV-008、IF-001、IF-005
- 最小上下文包：
  - 基线：P2-T2 完整实验 Hybrid 路径。
  - 必读代码与证据：`src/elden_rag/application/search_service.py`、运行配置 loader、CLI/API health/version/search 测试、`src/elden_rag/retrieval/vector.py::VectorRetriever.open`、公开 profile 测试。
  - 按需读取条件：只有 API schema 需要可选诊断字段时读取对应 Pydantic response 与 OpenAPI 快照；日志泄漏时读取日志配置。
  - 禁止扩大：不新增远程服务、自动重试下载、账户权限或 P3 answer 接口。
- 影响组件：应用装配、CLI/API 可选诊断、配置、故障注入和 public-demo 测试。
- 实施约束：Vector 初始化/查询失败不得保留部分 Hybrid 候选；P1 失败仍按既有 503 语义；日志不写完整 Evidence、向量或本机私有路径。
- 验收标准：
  - 模型缺失、manifest 错配、侧车损坏、后端异常和超时均原子回退 P1并给出稳定诊断码。
  - 现有请求/响应必填字段和状态兼容；`public-demo` 不加载本地模型/向量。
  - P1 acceptance 指标、逐查询边界和禁用路径保持冻结结果。
- 最小验证：五类故障注入、API/CLI 兼容、public-demo 隔离和 P1 fallback 测试。
- 阶段收尾验证：P2.1 dev 正确性全套、P1 acceptance 非回归、相关 API 契约与语法检查。
- 完成证据：`SearchService` 已提供向量故障原子回退、后端/通道耗时和降级诊断；显式 PvP、精确实体、空/歧义和 public-demo 隔离测试通过，默认 `config/rag/hybrid.toml` 未启用 Hybrid。
- 阻塞原因：无

### P3-T1 — 建立只读 NumPy 向量查询后端

- 状态：已完成
- 用户结果：获得一个无需本地向量数据库过滤的低延迟候选后端，并与现有向量结果保持同一语义。
- 范围：读取现有 `.npy` 向量、稳定行映射、预计算过滤侧车、TopK 和完整性校验；不选择正式方案。
- 依赖：P2-T3
- 设计引用：REQ-003、REQ-007、DEC-004、DEC-008、INV-006、IF-002、MIG-003
- 最小上下文包：
  - 基线：P2 完成工作树、现有 BGE small cache 与 vector manifest。
  - 必读代码与证据：`src/elden_rag/retrieval/vector.py::VectorQueryStore`、`src/elden_rag/evaluation/vector_benchmark.py` 的 brute-force 路径、embedding cache manifest、`src/elden_rag/storage/vector_store.py::VectorHit` 与过滤语义。
  - 按需读取条件：只有矩阵/ID 顺序不明时读取 embedding cache writer；过滤映射缺字段时读取 vector payload builder。
  - 禁止扩大：不重新编码文档、不换模型、不读 acceptance、不把完整文本写入侧车、不新增基础生产依赖。
- 影响组件：新的只读矩阵 store、版本化过滤侧车/manifest、向量后端协议测试、可选依赖配置。
- 实施约束：使用内存映射；query vector 与文档向量协议严格绑定；过滤前/后复核；并列以稳定 ID 排序；侧车原子写入且全量 hash。
- 验收标准：
  - 13,988 行与 chunk/evidence/entity/filter 映射一一对应，篡改或错配拒绝打开。
  - 固定样例 TopK 与 brute-force 参考一致，所有 scope 过滤无越界。
  - 禁用 Hybrid 时 NumPy 不导入/打开；缓存路径遵循 `D:\Tools` 约束。
- 最小验证：小矩阵 TopK、过滤、tie、hash/顺序错配和内存映射测试。
- 阶段收尾验证：等待 P3-T3 统一质量与性能对比。
- 完成证据：`artifacts/rag/p1-4529453fc01e697b/p2_1/numpy_mmap_sidecar/vector-manifest.json` 已绑定 13,988 个 chunk 点；完整 hash、mmap、过滤和确定性 TopK 测试通过。
- 阻塞原因：无

### P3-T2 — 建立扁平 payload Qdrant 对照后端

- 状态：已完成
- 用户结果：获得保持 Qdrant 能力但移除嵌套过滤瓶颈的可比较实现。
- 范围：新建扁平 payload collection、过滤构造、完整性 manifest 和对账；不覆盖旧 collection，不选择正式方案。
- 依赖：P3-T1
- 设计引用：REQ-003、REQ-007、DEC-004、INV-002、INV-006、IF-002、MIG-003
- 最小上下文包：
  - 基线：P3-T1 的统一 Vector 后端协议与同一向量缓存。
  - 必读代码与证据：`src/elden_rag/storage/vector_store.py::_payload_for_chunk`、`VectorStore._query_filter`、`VectorStore.search`、旧 vector manifest、`tests/rag/retrieval/test_vector.py`。
  - 按需读取条件：只有过滤 API 行为不明时查阅当前锁定 `qdrant-client` 的本地文档/类型；点数或 hash 不一致时读取 collection fingerprint 逻辑。
  - 禁止扩大：不部署远程 Qdrant、不升级依赖、不覆盖旧 collection、不改变事实/Chunk/向量。
- 影响组件：版本化 Qdrant v2 builder/store、扁平 payload schema、manifest 和对账测试。
- 实施约束：entity type、content scope、stat context、public-only 等过滤字段扁平且可索引；payload 不含文本/source_refs；旧索引只读。
- 验收标准：
  - 新 collection 点数、向量和实体映射与源 manifest 一致。
  - 所有过滤样例与 NumPy/brute-force 参考一致，旧 nested collection 字节不变。
  - 无过滤和组合过滤耗时均被独立记录，异常时可关闭并回到 P1。
- 最小验证：扁平 payload 构建、过滤、TopK、完整性和旧 collection 不变测试。
- 阶段收尾验证：等待 P3-T3 统一质量与性能对比。
- 完成证据：`artifacts/rag/p1-4529453fc01e697b/p2_1/qdrant_flat_payload/vector-manifest.json` 已绑定 16,645 个扁平 chunk/entity 点；与 NumPy 的过滤/TopK 对账通过，旧 nested Qdrant 路径未覆盖。
- 阻塞原因：无

### P3-T3 — 对比后端并锁定唯一 Hybrid 方案

- 状态：已完成（无合格方案）
- 用户结果：看到两个本地后端在相同查询上的质量、证据、速度和资源对比，并得到不可变的唯一选择。
- 范围：只运行 P2.1 dev；有限比较后端、预登记 guards/RRF 参数；生成选择报告；不读或执行 acceptance。
- 依赖：P3-T2
- 设计引用：REQ-003、REQ-004、REQ-005、REQ-007、DEC-004、DEC-005、INV-002、INV-003、INV-005、IF-002、IF-004
- 最小上下文包：
  - 基线：P3-T1/P3-T2 两后端及 P1/P2 正确性门禁。
  - 必读代码与证据：`evals/p2_1/dev.jsonl` 与 experiment plan、两个 store manifest、Hybrid benchmark dev 入口、Evidence Hydrator 诊断。
  - 按需读取条件：只对预登记失败类别读取 dev 逐查询候选；性能异常只读取分段 timing 和对应后端路径。
  - 禁止扩大：不得打开 P2.1 acceptance、不得回看旧 P2 acceptance 调参、不得增加计划外参数/模型/第三后端、不得放宽门槛。
- 影响组件：P2.1 dev benchmark、选择报告、锁定实验配置和相关测试。
- 实施约束：一次只测一个后端；同一模型/vector/query/filter/TopK；先要求正确性等价再比较性能；质量等价时按 p95、依赖和恢复复杂度排序。
- 验收标准：
  - 报告包含逐查询排名/证据/状态/边界、分段 p50/p95/cold、峰值 RAM、磁盘、hash 和差异解释。
  - 入选方案 dev Macro MRR 或 Recall@20 相对 P1 提升至少 0.03，证据/状态 100%，边界错误 0，完整 p95 ≤ 138.42 ms。
  - 唯一 config 与 backend manifest hash 锁定；未选方案不进入正式 profile。
- 最小验证：dev-only 防泄漏、后端等价、报告 schema、选择确定性和配置 round-trip 测试。
- 阶段收尾验证：锁定选择报告并复核 acceptance 从未打开、运行或写入。
- 完成证据：`artifacts/rag/p1-4529453fc01e697b/reports/p2_1-dev.json` 记录 24 个候选（每后端 12 个），`eligible_count=0`、`selection.selected=null`。NumPy 完整查询 p95 约为 `314.99–421.44 ms`，扁平 Qdrant 约为 `482.64–638.09 ms`；质量增益虽达到开发集方向，但禁止结果、地点 Top20 缺失和性能硬门禁未通过。
- 阻塞原因：没有候选满足“证据/状态/边界/性能”联合门禁；按协议不锁定后端，也不执行 acceptance。

### P4-T1 — 执行一次性 P2.1 准入并原子决定正式路径

- 状态：未执行（按协议终止）
- 用户结果：通过一次不可重复的独立验收，明确得到“启用 Hybrid”或“继续使用 P1”的可信决定。
- 范围：验证选择 hash、执行一次 P2.1 acceptance 与 P1 非回归、写不可变报告/收据并切换或保持正式配置；不调参、不修复验收暴露的问题。
- 依赖：P3-T3
- 设计引用：REQ-004、REQ-005、REQ-007、DEC-006、INV-001、INV-003、INV-005、IF-004、MIG-002
- 最小上下文包：
  - 基线：P3 锁定选择报告、唯一配置与后端 manifest。
  - 必读代码与证据：P2.1 experiment plan/manifest、选择报告、一次性 acceptance runner、P1 baseline manifest、正式 profile 配置入口。
  - 按需读取条件：报告生成失败只读取收据和未完成产物；门禁失败只记录对应逐查询证据，不进入实现代码修复。
  - 禁止扩大：不得改变参数、重新运行 acceptance、覆盖报告、把旧 P2 指标并入新 P2.1 指标或启用 Reranker。
- 影响组件：P2.1 acceptance 报告/收据、正式 profile 配置、准入测试和阶段台账。
- 实施约束：运行前创建独占收据；固定输出位置；P2.1 与 P1 指标分区；质量与性能联合原子判定；失败保持 P1。
- 验收标准：
  - Macro MRR 或 Recall@20 增益 ≥ 0.03，evidence contracts 与状态准确率 100%，所有 forbidden/boundary/relationship/PvP 错误为 0。
  - P1 name Recall@5、overall Recall@20、引用和边界不低于冻结值；完整 warm p95 ≤ 138.42 ms，cold ≤ 2 s。
  - 重复调用在模型/查询执行前拒绝；正式配置与决策一致且无半启用状态。
- 最小验证：选择 hash/固定路径/独占收据/拒绝覆盖测试，以及单次冻结运行。
- 阶段收尾验证：只读复核逐查询结果、门禁计算、正式 profile 和 P1 fallback。
- 完成证据：实际 dev 选择为空，因此没有创建 `p2_1-acceptance.json`、`acceptance-receipt.json` 或 `p2_1-decision.json`；这符合“先锁定唯一候选、再一次性读取 acceptance”的 fail-closed 策略。`tests/rag/evaluation/test_p21_benchmark.py` 已覆盖独占收据和重复运行拒绝。
- 阻塞原因：P3 没有合格选择；需要新的协议/参数版本后才可重新进入准入流程。

### P5-T1 — 冻结 P2.1、回滚证据与 Reranker 后续结论

- 状态：已完成（未准入结案）
- 用户结果：获得可复现、可回退的 P2.1 最终基线，并明确 Reranker 是否值得另立 P2.2，而不是处于含糊半成品状态。
- 范围：最终报告/manifest、配置/索引/报告 hash、完整验证、README/评测文档、回滚演练和 Reranker 触发报告；不下载或实现 Reranker。
- 依赖：P4-T1
- 设计引用：REQ-006、REQ-007、REQ-008、DEC-007、DEC-008、INV-005、INV-006、INV-007、INV-008、MIG-003、MIG-004
- 最小上下文包：
  - 基线：P4 准入决定及不可变报告。
  - 必读代码与证据：P2.1 选择/acceptance 报告、正式配置、后端 manifest、发布清单、README/evals 文档、当前 P2 freeze 模式。
  - 按需读取条件：只有 manifest mismatch 时读取对应文件；Reranker 判断只读取 P2.1 dev 的 Top20/rank 分布，不查模型候选。
  - 禁止扩大：不新增功能、不运行第二次 acceptance、不下载 Reranker、不清理旧/未选派生产物或用户改动。
- 影响组件：P2.1 final report/manifest、README、`evals/README.md`、本执行台账和最终测试证据。
- 实施约束：历史文件不可覆盖；manifest 覆盖传递代码、配置、依赖、schema、数据、模型 revision、索引和报告；Reranker 只输出 P2.2 trigger/no-trigger。
- 验收标准：
  - 关闭/损坏 Hybrid 均恢复 P1；通过时正式 Hybrid 可重启复现，失败时正式 profile 明确为 P1。
  - 最终清单逐项 hash 复核通过，旧 P1/P2 资产字节不变，public-demo 无本地数据/路径泄漏。
  - 仅当 Hybrid 已准入且 dev 存在稳定 Top20 内排序不足，报告才建议 P2.2；Reranker 配置始终关闭且模型未下载。
  - 文档如实报告采用/未采用、质量、证据、性能、失败案例和安装缓存位置。
- 最小验证：freeze 幂等、manifest 全量复核、P1 回退、public-demo 隔离、Reranker 未加载检查。
- 阶段收尾验证：`uv run pytest -q`、`uv lock --check`、`uv sync --dry-run`、`uv run python -m compileall -q src tests/rag`、最终设计漂移和工作树审计。
- 完成证据：默认正式配置仍为 `enabled = false`；Reranker 未实现、未下载、未进入路径。`freeze-p2-1` 只读校验 dev 门禁、冻结 build、两种后端 manifest 和正式配置，并生成不可覆盖的 `artifacts/rag/p1-4529453fc01e697b/reports/p2_1-final.json` 与 `artifacts/rag/p1-4529453fc01e697b/p2_1/p2_1-final-manifest.json`；不读取 acceptance、不加载模型、不执行检索。全量测试、`uv lock --check`、`uv sync --dry-run`、`compileall`、旧资产 hash 和最终工作区审计完成；失败策略明确为保留 P1，不清理用户既有改动。
- 阻塞原因：无；P4 acceptance 未执行是门禁保护结果，不是未记录的失败。

## 4. 阶段完成证据

| 阶段 | 完成证据 |
|---|---|
| P1 | 协议与资产冻结测试通过；`evals/p2_1/manifest.json` 绑定设计、schema、32/16 数据与 P1 基线。 |
| P2 | protected admission、证据补水、guards、故障回退与兼容测试通过；默认正式 profile 仍为 P1。 |
| P3 | 两后端 manifest 和真实 dev 报告完成；24 候选、0 个合格选择，联合门禁未通过。 |
| P4 | 未执行 acceptance；无候选时不创建一次性收据，避免把无意义的验收结果写入冻结路径。 |
| P5 | `freeze-p2-1` 生成不可覆盖的最终报告/manifest，失败回退和 Reranker 边界结论冻结；全量验证与旧资产只读审计通过。 |

## 5. 最终审计

- 审计状态：已完成（未准入结案）
- 审计范围：设计 ID 覆盖、评测隔离、测试与构建、质量/证据/性能门禁、安全与数据、兼容与回滚、Reranker 边界、设计漂移、文档和工作树
- 审计证据：设计指纹 `41f5697cef95764173130b887deabc9ab0ee1b39525acc03f54a539b01efbbe0`；P2.1 dev 报告的 acceptance_used 为 false；默认 P1 配置、P1/P2 历史 hash、两种后端 manifest、测试/锁文件/语法检查均已复核。结案产物为 `artifacts/rag/p1-4529453fc01e697b/reports/p2_1-final.json` 和 `artifacts/rag/p1-4529453fc01e697b/p2_1/p2_1-final-manifest.json`。

## 6. 执行规则

1. 只有用户另行授权后才能实施；批准设计不等于授权实施。
2. 任何时刻最多一个任务单执行；每个任务完成后写回证据并重新生成下一执行包。
3. 先校验设计契约指纹，再加载当前任务单、对应设计 ID 和最小上下文包；不得读取完整设计或仓库。
4. 只启动依赖与阶段门禁已满足的编号最小任务单，不提前实施后续任务。
5. 失败时记录阻塞与恢复条件，不越过依赖；acceptance 失败不得通过调参或重跑修复。
6. 任务和阶段均需验证证据；最终阶段后必须完成最终审计。
7. 任务拆分、顺序和上下文调整可原位更新台账；实质设计变化返回 my-discuss-design 重新确认，再由对应设计 Skill 成文、批准和绑定。
8. 聊天记录不能替代台账；不得假定发生过上下文压缩。
9. 下载、模型、工具和缓存必须使用 `D:\Tools`；未经用户另行批准不得占用 C 盘或引入远程服务。

## 7. 批准

- 批准人：用户（本次“完成 P2.1”请求）
- 批准状态：已批准
- 实施授权：已授权（本次 P2.1 范围）
- 残余风险：当前开发集没有满足联合门禁的候选，正式 Hybrid 未启用；若要继续追求准入，必须另起协议版本处理 CPU 延迟、地点 Top20 和禁止结果问题，不能读取本次 acceptance 或事后调参。

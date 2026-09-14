# P2.1 结构化证据感知 Hybrid 准入

- 文档状态：草稿
- 设计标识：ELDEN-RAG-P21-001
- 设计类型：变更
- 设计对象：`elderring` 仓库的检索编排、Hybrid 向量后端、证据组装与 P2.1 准入评测
- 输入包状态：已确认
- 执行文档：`EXECUTION.md`
- 最后更新：2026-09-13

## 1. 审核摘要

- 用户可见变化：在不牺牲 P1 精确/结构化证据、边界和回退能力的前提下，让向量召回真正进入可选正式检索路径；只有完整质量与延迟门禁同时通过才启用。
- 当前到目标：把当前仅融合 `BM25 + Vector` 的实验路径改为以完整 P1 为受保护基础、Vector 为增量召回、实体排名与证据选择分离的 P2.1 路径。
- 影响范围：`SearchService` 检索编排、Hybrid 配置与融合、证据补全、向量查询后端、P2.1 评测资产、冻结报告和运行诊断；P0/P1 数据与旧 P2 产物保持只读。
- 主要取舍：优先采用无远程服务、可回退且满足延迟预算的最小后端；接受在门禁失败时继续正式使用 P1，也不为了展示技术而强行启用 Hybrid 或 Reranker。
- 审核重点：请确认“Vector 只能增强不能替代 P1”“新验收集与旧 P2 验收隔离”“证据契约 100% 与 p95 138.42 ms 是硬门禁”“Reranker 留到 Hybrid 准入后的独立变更”四项决定。

## 2. 目标、范围与成功标准

### 2.1 需求与成功标准

| ID | 目标行为或质量要求 | 可观察成功标准 |
|---|---|---|
| REQ-001 | Hybrid 以完整 P1 的 Exact、Structured、BM25 为受保护基础，只在允许的意图和过滤范围内增加 Vector 候选。 | 启用 Hybrid 后，精确名称、结构化命中和正式关系不会被纯向量候选越级；禁用或故障时，同一请求恢复 P1 排名、状态和证据语义。 |
| REQ-002 | 实体排名与证据选择分离，并按查询意图为结果补齐可核验的正确类型证据。 | P2.1 验收集中所有适用正例的证据类型、最少数量、来源、实体归属、数据范围和确认关系契约通过率为 100%，悬空或跨实体证据为 0。 |
| REQ-003 | 解决 Qdrant Local 嵌套过滤造成的查询延迟，不预设必须保留某个向量存储实现。 | 在相同模型、向量、过滤和 TopK 下比较只读 NumPy 矩阵与扁平 payload Qdrant；入选后端在参考机器上完整 Hybrid 预热 p95 不高于 138.42 ms，首次冷查询不高于 2 s。 |
| REQ-004 | P2.1 的开发选择与最终验收严格隔离，旧 P2 acceptance 不得成为调参集。 | 新建并冻结 32 条 dev、16 条 acceptance，八个业务分层各为 4/2；规范化查询和等价组不跨集合，acceptance 在候选锁定后只执行一次且输出不可覆盖。 |
| REQ-005 | Hybrid 只有同时获得排序/召回净收益、完整证据、正确状态、零边界错误和合格性能时才进入正式路径。 | 在 P2.1 acceptance 上，Macro MRR 或 Recall@20 相对同次 P1 基线提高至少 0.03；状态准确率 100%，禁止结果、身份/形态、本体/DLC、PvE/PvP、关系和引用边界错误均为 0；P1 冻结验收指标不下降。 |
| REQ-006 | Reranker 保留为有证据触发的候选能力，不用于掩盖召回、证据或底层延迟问题。 | P2.1 只输出触发/不触发结论且保持 Reranker 关闭；仅当 Hybrid 已正式准入且开发证据显示正确候选稳定进入 Top20 但排序不足时，才允许单独设计 P2.2。 |
| REQ-007 | 所有新增索引、配置、评测和决定均可复现、可审计、可回滚。 | 报告绑定 P1 build、代码、配置、模型 revision、向量、过滤侧车、数据集和选择结果哈希；删除派生向量产物后可重建；切换配置即可回退 P1。 |
| REQ-008 | 不改变现有搜索请求/响应的业务兼容性和本地/公开数据边界。 | 现有 CLI/API 契约测试继续通过；新增诊断字段向后兼容；`public-demo` 不读取本地完整向量或模型，任何下载和缓存均显式位于 `D:\Tools`。 |

### 2.2 范围与非目标

- 范围内：P2.1 评测协议；四通道检索编排；Vector 意图/过滤门禁；实体级融合；证据补全；NumPy 与扁平 Qdrant 查询后端对比；故障回退；一次性准入；冻结清单和 Reranker 触发结论。
- 范围外：P3 自然语言答案、UI、远程 Qdrant/远程推理、Embedding 模型重新海选、修改 P0/P1 数据、修改 P1 acceptance、覆盖旧 P2 报告，以及 Reranker 模型下载或正式集成。
- 非目标：让所有请求都经过向量、用评测标注驱动运行时证据选择、通过放宽延迟或证据标准获得准入、引入 LangChain/LlamaIndex/新数据库或高并发服务架构。

### 2.3 治理与约束

- 治理级别：严格；原因是变更会影响正式检索排序、证据可信度、冻结验收和运行依赖。
- P1 build `p1-4529453fc01e697b`、P1 acceptance、旧 P2 dev/acceptance 及历史报告只读；不得以任何修复名义重跑或改写旧 P2 acceptance。
- 当前工作树含用户未提交和未跟踪内容，实施只能修改本执行文档列出的范围，不得清理、重置或覆盖无关改动。
- 模型、工具、uv 缓存和临时下载统一放在 `D:\Tools`；基础 P1 安装不得强制加载向量模型或 Qdrant。
- P2.1 完成不等于 Hybrid 必须采用：门禁失败时，以正式 profile 保持 P1、失败证据冻结且无半启用状态作为正确完成结果。

## 3. 证据与问题定义

### 3.1 当前行为与证据

- FACT-001：正式 `SearchService` 当前编排 Exact、Structured、BM25 三个通道并通过 `fuse_candidates` 形成 P1 结果；证据：`src/elden_rag/application/search_service.py::SearchService.search`。
- FACT-002：P2 实验配置只给 `bm25` 和 `vector` 正权重，`HybridConfig` 也要求这两个通道存在；证据：`config/rag/hybrid.toml`、`src/elden_rag/retrieval/hybrid.py::HybridConfig.from_toml`。
- FACT-003：当前 Hybrid benchmark 在启用路径只把 BM25 与 Vector 候选传给 `HybridEngine.fuse`，因此 P1 的 Structured 证据不会自然进入融合结果；证据：`src/elden_rag/evaluation/hybrid_benchmark.py::_evaluate_config`。
- FACT-004：审计后的 P2 acceptance 中，P1/Hybrid 的实体排序 Macro MRR 分别为 `0.681548`/`0.801786`，Hybrid 增益为 `+0.120238`，但 Recall@20 增益为 `0`；证据：`artifacts/rag/p1-4529453fc01e697b/reports/p2-final-audited-v3.json`。
- FACT-005：同一审计记录 Hybrid 有 1 个状态错误、1 个禁止结果、1 个边界错误且证据契约未通过；离线证据审计显示 14 条适用正例中 P1 通过 8 条、Hybrid 通过 6 条，并有 2 条结构化证据退化；证据：`artifacts/rag/p1-4529453fc01e697b/reports/p2-evidence-audit-v2.json`。
- FACT-006：历史 Hybrid 完整查询预热 p95 为 `514.018 ms`；dev 拆分探针显示编码约 `7.41 ms`，无过滤 Qdrant 查询约 `3.6–4.9 ms`，嵌套过滤约 `243–255 ms`，瓶颈位于 Qdrant Local payload/nested 过滤；证据：`docs/project/EXECUTION.md` 的 P2 Hybrid 完成证据及 `p2-hybrid-dev.json`。
- FACT-007：已选 BGE small 的 13,988×512 float32 向量文件为 28,647,552 bytes，并已保存在 NumPy `.npy` 缓存；证据：`artifacts/rag/p1-4529453fc01e697b/embedding-cache/bge-small-zh-v1-5/vectors.npy` 及其 manifest。
- FACT-008：Reranker 未触发、未下载模型且当前配置关闭；14 条 P2 正例中 11 条 rank 1、2 条正确候选在 Top20 内但靠后、1 条漏召回；证据：`config/rag/reranker.toml`、`p2-final-audited-v3.json`。
- FACT-009：旧 P2 acceptance 已运行并揭晓，现有命令会阻止覆盖，但它不再满足“未知最终门禁”的调参隔离条件；证据：`evals/README.md` 与 `src/elden_rag/evaluation/hybrid_benchmark.py::_reserve_acceptance_run`。

### 3.2 目标行为与代表场景

- 正常：用户以语义改写描述实体或主题时，Exact/Structured/BM25 先保留可靠锚点，Vector 增加词法未召回的候选；实体融合后按意图从 SQLite/Chunk 选择对应证据并返回来源。
- 正常：用户询问“在哪里获得”“某项 PvE 数值”或确认人物关系时，Structured/正式关系证据具有硬优先级；Vector 可以补实体但不能把文本共现伪装成获取、数值或确认关系。
- 边界：空查询、歧义、精确实体、显式 PvP、base/DLC、身份/形态及 `public-demo` 请求沿用 P1 门禁；无可靠增量价值时不执行 Vector。
- 失败：向量模型、索引、侧车或完整性校验失败时，服务记录降级原因并返回 P1 结果；不得返回部分融合结果或静默改变证据语义。
- 失败：候选实体存在但缺少当前意图要求的证据时，不生成该事实；事实型主结果不能满足证据契约时应被排除或降为明确弱证据，而不是借用其他实体证据。

### 3.3 推断、待验证项与基线

- 基线：Git 提交 `374801972258a321235d861b60276e7ce71fdb8a`；工作树为已有脏状态；冻结数据为 `p1-4529453fc01e697b`；证据核验日期 2026-09-13。
- INFER-001：对约 28.6 MB、13,988 行的归一化向量矩阵，内存映射加预计算过滤行号可能比 Qdrant Local 嵌套过滤更适合当前单机低并发规模；依据：无过滤 Qdrant 很快而嵌套过滤占主要延迟，且矩阵规模可控。该推断必须由 P2.1 dev 同机对比确认。
- INFER-002：先按实体排名、再按查询意图补全证据，可以保留 Vector 的语义召回收益并修复 BM25+Vector 合并时丢失 Structured 证据的问题；依据：现有证据退化来自通道缺失，而 SQLite 中仍保留结构化事实和来源。
- VERIFY-001：NumPy 内存映射、全量矩阵点积、过滤后矩阵点积三种执行顺序的 p50/p95、冷启动、峰值 RAM 与 TopK 确定性；验证边界：只用冻结 P1 build 和新 P2.1 dev，不读 acceptance。
- VERIFY-002：将 Qdrant payload 扁平化后能否在相同过滤语义下进入 138.42 ms 完整路径预算；验证边界：只重建派生 collection，不更改 Chunk、实体或过滤语义。
- VERIFY-003：运行时基于 QueryPlan 而不是黄金集标注推导证据契约时，是否能在所有 P2.1 dev 分层中正确选择 acquisition/stat/relationship/text 等证据；验证边界：失败只回到证据解析和通道编排，不修改 acceptance。
- VERIFY-004：当前冻结 planner 未覆盖的一类关系转述能否通过通用、开发集驱动的规则修复且不扩大文本共现为正式关系；验证边界：只使用 P2.1 dev 和既有关系反例。
- VERIFY-005：所选本地后端与模型首次加载、模型缓存位置和故障回退是否满足 P1 不强制加载向量依赖；验证边界：干净进程、禁用配置和损坏侧车三类测试。

## 4. 设计契约

### 4.1 架构、组件与影响边界

```mermaid
flowchart LR
    Q[SearchRequest] --> P[QueryPlanner]
    P --> E[Exact]
    P --> S[Structured / Confirmed Relation]
    P --> B[BM25]
    P --> G{Vector guard}
    G -->|允许且需要增量召回| V[Vector backend]
    G -->|不允许或故障| N[P1 only]
    E --> F[Guard-aware entity fusion]
    S --> F
    B --> F
    V --> F
    N --> F
    F --> H[Evidence Hydrator]
    H --> C[Evidence contract check]
    C --> O[Fold / Page / SearchResponse]
```

- `SearchService` 继续拥有 QueryPlan、P1 通道、折叠、分页和响应投影；只增加可选 Hybrid runtime，不建立第二套服务语义。
- `HybridEngine` 从“只融合 BM25+Vector”改成接收完整通道结果。Exact、Structured 和确认关系是受保护锚点；BM25 与 Vector 提供可比较的语义候选，Vector 分数不得绕过请求过滤或关系确认。
- 新的 Evidence Hydrator 位于实体融合与展示折叠之间。它消费 QueryPlan、实体 ID、原始通道证据和只读 Repository，按意图选择/补齐证据，再执行来源、实体归属、scope 和关系确认检查；不得读取评测记录。
- Vector 后端复用现有 `VectorQueryStore` 边界。候选 A 读取 `.npy` 内存映射及不可变过滤侧车；候选 B 使用扁平 payload Qdrant collection。两者输出相同 `VectorHit`/`Candidate` 语义。
- 保持不变：P0/P1 schema 与输入、P1 build、现有 `SearchRequest`/`SearchResponse` 必填字段、P1 排名配置、公开数据所有权、旧 P2 报告和 Reranker 关闭状态。

### 4.2 设计决定

| ID | 决定与理由 | 映射需求 | 现有/更简单方案为何不足 | 成本与回滚 |
|---|---|---|---|---|
| DEC-001 | Hybrid 采用“P1 受保护锚点 + Vector 增量召回”，而不是用 BM25+Vector 替换 P1。Exact/Structured/确认关系保持硬优先级，其他候选再做确定性融合。 | REQ-001、REQ-005 | 当前替换式路径丢失 Structured；四路一律同权 RRF 又可能让语义相似度推翻精确事实。 | 编排与诊断更复杂；关闭 Hybrid 即回到原 `fuse_candidates`。 |
| DEC-002 | 将实体排序和证据选择拆开，引入基于 QueryPlan 的 Evidence Hydrator；事实型结果缺证时失败关闭。 | REQ-002、REQ-005 | 直接合并候选自带 evidence IDs 只能保留召回通道碰巧携带的证据，不能保证意图要求的类型、数量与来源。 | 增加一次有界 SQLite 读取和契约检查；可关闭新路径恢复 P1 原投影。 |
| DEC-003 | Vector 仅在预登记意图、请求过滤已解析、空/歧义/高置信 P1 快速路径不适用时执行；过滤在后端召回前生效并在候选投影时复核。 | REQ-001、REQ-003、REQ-008 | 所有查询都向量化会增加延迟，并扩大负语义、PvP 和身份边界误命中。 | 可能放弃少量召回机会；可通过版本化 guards 回滚单个意图。 |
| DEC-004 | 在同一 dev 协议下实现并比较只读 NumPy 矩阵与扁平 Qdrant，不预先指定胜者；质量等价时选择 p95 更低、依赖和恢复更简单者。 | REQ-003、REQ-007 | 继续调 Qdrant nested 参数不能消除已定位的过滤结构瓶颈；直接只做 NumPy 又缺少可核验对照。 | 短期维护两个实验后端；正式只启用一个，未选后端保留测试或移出正式安装组。 |
| DEC-005 | 新建 `evals/p2_1/` 冻结协议；旧 P2 acceptance 只作为历史失败证据，不用于候选选择、阈值修改或最终准入。 | REQ-004、REQ-005 | 旧 acceptance 已揭晓，继续使用会造成门禁泄漏；仅用旧结果修代码无法证明泛化。 | 需要新增人工标注；可在实施前停止而不改变运行代码。 |
| DEC-006 | P2.1 采用单次、不可覆盖的最终 acceptance，并同时运行 P1 冻结非回归；准入是一个原子配置决定。 | REQ-004、REQ-005、REQ-007 | 可重复验收或分别放行质量/性能会诱发事后调参和半启用状态。 | 验收失败后必须另起协议版本；回滚为正式 P1。 |
| DEC-007 | Reranker 不属于本次实现；P2.1 只根据已准入 Hybrid 的开发证据输出 P2.2 触发建议。 | REQ-006 | Reranker 不能修复 Top20 漏召、证据缺失或向量后端延迟，在 Hybrid 未准入时加入会混淆根因。 | 暂不获得可能的排序增益；未来独立设计、独立验收并可单独回滚。 |
| DEC-008 | Hybrid 依赖保持可选；任何模型/工具/cache 位于 `D:\Tools`，`public-demo` 和基础 P1 不加载它们。 | REQ-007、REQ-008 | 把模型与向量依赖放入基础安装会增加 C 盘占用、启动成本和公开数据风险。 | 本地 Hybrid 启动需显式安装/配置可选组；缺失时带诊断回退 P1。 |

### 4.3 不变量

| ID | 不可破坏的行为或规则 | 验证方式 |
|---|---|---|
| INV-001 | P1 的 Exact、Structured、BM25、状态、边界和证据语义保持可独立运行，Hybrid 关闭时结果与冻结基线一致。 | P1 acceptance、禁用路径契约测试、逐查询结果对比。 |
| INV-002 | Vector 只增加候选，不得推翻精确名称、显式结构化过滤、确认关系、身份/形态、本体/DLC 或 PvE/PvP 硬约束。 | 代表反例、禁止结果和边界矩阵测试。 |
| INV-003 | 每个用户可见事实绑定属于该实体、符合请求 scope、具有有效来源且类型正确的 Evidence；缺证时不返回该事实。 | Evidence Hydrator 单元测试、离线契约审计、悬空引用检查。 |
| INV-004 | 评测标注只用于离线评价，不进入 QueryPlan、运行时路由、证据选择或排序。 | 依赖审计、接口测试和生产包扫描。 |
| INV-005 | P1/P2 历史 acceptance、报告和 manifest 字节不变；P2.1 acceptance 运行一次且不能覆盖。 | SHA-256 复核、独占收据和重复运行拒绝测试。 |
| INV-006 | SQLite、NumPy 侧车和 Qdrant 都是可重建派生索引，不拥有事实；模型 revision、向量顺序和过滤映射必须与 P1 build 严格绑定。 | 双重建、全量 hash、错配/篡改拒绝测试。 |
| INV-007 | 向量能力故障时不得返回部分 Hybrid 结果；必须明确降级到完整 P1，并在诊断/健康状态中可见。 | 模型缺失、索引损坏、超时和配置关闭故障注入。 |
| INV-008 | `public-demo` 不访问本地完整语料、模型缓存或未发布向量；完整游戏文本不进入模型缓存清单、日志或可提交报告。 | 公开 profile 隔离测试、发布扫描和日志审查。 |

### 4.4 接口与兼容契约（按需）

| ID | 接口、输入/输出、失败语义与兼容要求 |
|---|---|
| IF-001 | `SearchService` 保持现有 `search(SearchRequest) -> SearchResponse` 业务接口；可选 Hybrid runtime 由显式配置注入。新增 `retrieval_profile`、后端、通道耗时和降级原因只能作为向后兼容诊断，不能改变既有必填字段语义。 |
| IF-002 | Vector 后端接受同一归一化 query vector、TopK、entity type、content scope、stat context 和 public-only 过滤，返回稳定排序的 `VectorHit`；分数并列以稳定 ID 断开，后端不得返回过滤外候选。 |
| IF-003 | Evidence Hydrator 输入 QueryPlan、排序实体、原始候选证据和只读 Repository，输出经验证的实体证据集合与缺证诊断；禁止接收 golden-set record 或 `required_entity_ids`。 |
| IF-004 | P2.1 benchmark 分为 `dev` 与 `acceptance`；dev 可重复且只写版本化选择报告，acceptance 必须绑定选择报告哈希、在执行前创建独占收据、固定唯一输出路径并拒绝覆盖。 |
| IF-005 | 正式 Hybrid 启用失败时，CLI/API 仍返回 P1 搜索结果并暴露降级诊断；若 P1 索引本身不可用，沿用现有索引未就绪失败语义，不用向量结果代替事实路径。 |

### 4.5 数据、迁移与回滚契约（按需）

| ID | 所有权、状态转换、迁容窗口与回滚条件 |
|---|---|
| MIG-001 | 新增 `evals/p2_1/` schema、dev、acceptance、manifest 和 experiment plan；先冻结数据及哈希，再允许实现或参数选择。旧 `evals/p2/` 只读，任何重用查询必须通过规范化与等价组去重审计。 |
| MIG-002 | 新 Hybrid v2 配置与当前关闭的 `config/rag/hybrid.toml` 并存到准入完成；只有最终门禁通过才原子切换正式 profile。失败或回滚时正式配置继续/恢复 P1，实验配置不得被误认为已采用。 |
| MIG-003 | NumPy 侧车或扁平 Qdrant collection 写入 `artifacts/rag/{build_id}/` 下新的版本化位置，并绑定源向量和 P1 manifest；旧 Qdrant collection 不原地迁移或覆盖。 |
| MIG-004 | P2.1 报告和最终 manifest 使用新的不可变文件名；旧 `p2-hybrid.json`、`p2-final*.json`、`p2-manifest*.json` 永不修改。回滚只切配置和删除可重建的新派生索引，不回写 P0/P1。 |

### 4.6 可观测性、运维与安全边界

- 每次 dev/acceptance 报告记录各通道召回数、后端/编码/融合/补证/总耗时、路由原因、降级原因、证据契约、状态与边界计数、峰值 RAM、磁盘和环境版本。
- 正式运行只记录 ID、版本、耗时和错误类型，不记录完整受限 Evidence 文本、查询向量或模型输入；公开报告不得泄露本机完整路径。
- `D:\Tools\elden-rag\models` 与 `D:\Tools\uv-cache` 是推荐缓存根；实现不得自动下载到 C 盘。缺失模型时提示显式配置并回退 P1。
- 本变更不涉及：账户、权限提升、网络服务、写入事实库或远程数据发送；所有新运行状态均为本地只读检索和可删除派生产物。

## 5. 失败、风险与恢复

| 风险或失败模式 | 影响/触发条件 | 缓解、降级、恢复或人工门禁 | 关联 ID |
|---|---|---|---|
| Vector 再次替换而非增强 P1 | Structured/Exact 证据或边界回归 | 通道完整性断言、受保护锚点测试；失败即关闭 Hybrid | REQ-001、DEC-001、INV-001、INV-002 |
| Evidence Hydrator 过度补证 | 将同实体无关事实或跨实体证据附给结果 | 按意图白名单、实体/source/scope 复核、缺证失败关闭 | REQ-002、DEC-002、INV-003、IF-003 |
| 运行时代码读取黄金集 | 离线答案泄漏，评测失真 | 禁止依赖、生产包扫描和测试夹具隔离；发现即阻断准入 | REQ-004、INV-004 |
| NumPy 全量点积产生延迟或 RAM 抖动 | 完整路径超过预算 | 比较过滤前后计算顺序、预计算行号；不通过则选扁平 Qdrant 或保留 P1 | REQ-003、DEC-004、VERIFY-001 |
| 扁平 Qdrant 仍超时或过滤不等价 | 性能门禁失败或边界泄漏 | 与 brute-force TopK/过滤逐查询对账；不通过不得入选 | REQ-003、INV-002、IF-002、VERIFY-002 |
| 新 acceptance 与旧集合泄漏或被重复运行 | 不能证明泛化 | 先冻结 manifest、跨集合去重、独占收据、固定路径；失败后升级协议版本而非覆盖 | REQ-004、DEC-005、DEC-006、INV-005 |
| Hybrid 质量通过但正式启动缺少可选依赖 | 用户得到不一致路径 | 启动完整性检查、健康诊断和 P1 原子回退；文档化 D 盘安装 | REQ-007、REQ-008、DEC-008、INV-007 |
| 为追求 MRR 放宽证据或边界标准 | 指标提升但产品可信度下降 | 所有质量项为联合硬门禁，不能以平均分抵消错误 | REQ-005、INV-003 |
| Reranker 被提前引入 | 根因混淆、额外延迟和下载 | P2.1 明确禁止模型集成；只生成 P2.2 触发建议 | REQ-006、DEC-007 |
| 脏工作树发生无关覆盖 | 用户现有改动丢失或混入成果 | 每任务核对精确路径和 diff，不执行清理/重置；冲突时停止 | REQ-007、MIG-004 |

## 6. 交付阶段

`DESIGN.md` 不出现任务单 ID。阶段只描述稳定成果，具体任务拆分由 `EXECUTION.md` 维护。

| 阶段 | 稳定成果 | 依赖/进入条件 | 退出门禁 | 设计追踪 |
|---|---|---|---|---|
| P1 | P2.1 评测协议、32/16 数据划分、证据契约和一次性验收机制在任何运行代码修改前冻结。 | 本设计获批并获得实施授权 | schema/manifest/去重/哈希/独占策略检查通过，旧 P1/P2 文件未变 | REQ-004、DEC-005、DEC-006、INV-004、INV-005、MIG-001 |
| P2 | 完整 P1 受保护的 Hybrid 编排、Vector guards、Evidence Hydrator 和故障回退在默认关闭状态下完成。 | P1 门禁通过 | 四通道、证据、边界、禁用/故障回退和兼容测试通过 | REQ-001、REQ-002、REQ-008、DEC-001、DEC-002、DEC-003、INV-001、INV-002、INV-003、INV-007、IF-001、IF-003、IF-005 |
| P3 | NumPy 与扁平 Qdrant 后端以同一向量和过滤协议完成 dev 对比，并锁定唯一后端与 Hybrid 参数。 | P2 门禁通过 | TopK/过滤等价、资源报告完整；入选方案 dev 质量和 p95 达标，选择报告不可变 | REQ-003、REQ-007、DEC-004、DEC-008、INV-006、IF-002、MIG-003 |
| P4 | 锁定方案完成一次 P2.1 acceptance，形成采用 Hybrid 或保留 P1 的原子正式决定。 | P3 唯一选择已锁定 | 联合质量/性能/P1 非回归门禁完成，报告和收据不可覆盖，配置状态与决定一致 | REQ-004、REQ-005、DEC-006、INV-001、INV-005、IF-004、MIG-002 |
| P5 | P2.1 最终 manifest、回滚证据、运行文档和 Reranker 后续触发结论冻结。 | P4 决定完成 | 全量测试、清单哈希、公开隔离、P1 回退和设计审计通过；Reranker 仍关闭 | REQ-006、REQ-007、REQ-008、DEC-007、DEC-008、INV-006、INV-008、MIG-004 |

## 7. 验证策略

### 7.1 任务级反馈

- 数据任务：schema 校验、32/16 分布、等价组与规范化查询跨 P1/P2/P2.1 去重、manifest hash 和 acceptance 覆盖保护。
- 编排任务：精确/结构化硬优先级、Vector 意图门禁、四通道确定性、缺证失败关闭、P1 fallback 的聚焦单元测试。
- 后端任务：固定 query vector 的 TopK、并列排序、过滤等价、manifest/侧车篡改拒绝、禁用依赖不加载及微型性能冒烟。
- 每次任务完成前只运行最相关测试和语法检查；不在 P4 前读取或执行 P2.1 acceptance。

### 7.2 阶段门禁

- P1：冻结资产在任何检索实现变更前提交到工作树，哈希和只读策略可自动验证。
- P2：P2.1 dev 的所有 evidence contracts、状态和边界先通过；P1 acceptance 逐查询结果不回归；Hybrid 配置仍关闭。
- P3：NumPy/Qdrant 在同一输入下 required/forbidden、过滤和 Top20 结果等价或差异有有界解释；入选后端完整 Hybrid dev p95 ≤ 138.42 ms、冷查询 ≤ 2 s、峰值 RAM ≤ 8 GB、工作盘 ≤ 6 GB。
- P4：锁定配置只运行一次 P2.1 acceptance；Macro MRR 或 Recall@20 增益 ≥ 0.03，证据契约与状态 100%，所有边界错误为 0，P1 冻结指标不下降，性能达标。
- P5：`uv run pytest -q`、`uv lock --check`、`uv sync --dry-run`、`compileall`、重建/哈希、公开隔离、配置回退和最终 manifest 审计通过。

### 7.3 最终审查

- 逐项核对 REQ/DEC/INV/IF/MIG 覆盖、实际采用后端与选择报告一致、无 acceptance 后调参、旧产物字节未变。
- 核对基础 P1 不强制安装/加载 Hybrid 依赖，模型与缓存说明指向 `D:\Tools`，公开配置无本地回退。
- 核对 Hybrid 未通过时正式 profile 为 P1；通过时也能用单一配置关闭并恢复冻结 P1。
- 核对 Reranker 未下载、未进入正式路径；若触发条件成立，只记录为待单独批准的 P2.2 候选。
- 审查工作树，确保没有清理、覆盖或纳入本变更范围外的用户改动。

## 8. 批准

- 批准人：待用户确认
- 批准状态：待批准
- 批准范围：P2.1 变更设计与执行计划；实施需另行授权
- 残余风险：NumPy 与扁平 Qdrant 哪个能满足完整路径 p95、Evidence Hydrator 能否覆盖所有新验收契约仍需按冻结协议验证；门禁失败时接受继续正式使用 P1。

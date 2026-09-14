# P2.2 Hybrid 准入修复与验收隔离执行台账

- 执行状态：已完成（无候选结案，正式保持 P1）
- 设计文档：`DESIGN.md`
- 设计契约指纹：见 `evals/p2_2/experiment-plan.yaml` 的 `design_contract.design_sha256`
- 治理级别：严格
- 最后更新：2026-09-14

## 1. 执行快照

- 当前阶段：P5
- 当前任务单：P5-T1（已完成）
- 下一任务单：无
- 阻塞项：无候选结案；匹配 P2.2 NumPy manifest 与真实 dev/cold 均已执行，但证据、warm、cold 联合门禁未通过，外部 acceptance 未打开
- 最近完成：匹配 vector manifest、真实 dev/cold、带 `4bcf6324-r2` 后缀的 final report/manifest、P1 保留结论和外部保管方工具包
- 最近验证：P2.2 dev-only 32 条查询、全量回归、CLI/冻结命令、语法编译与锁文件检查（详见第 4/5 节）

## 2. 阶段门禁

| 阶段 | 稳定成果 | 进入条件 | 退出门禁 | 状态 |
|---|---|---|---|---|
| P1 | P2.2 协议、公开 dev 基线、合成协议测试与工作区外 acceptance 保管契约冻结 | 设计获批且实施获授权 | schema/manifest/hash/外部路径/receipt 规则通过；常规测试不读取真实 acceptance；旧资产 hash 不变 | 已完成 |
| P2 | 形态锚点、形态感知折叠与分层 Hybrid 融合通过正确性门禁 | P1 完成 | P2.1 dev 证据/状态 100%，forbidden/boundary 为 0，地点目标进入 Top20，P1 非回归 | 已完成（实现与合成回归；未宣称正式候选通过） |
| P3 | 批量证据、预计算索引、本地模型与真实 benchmark 通过 dev 联合门禁并锁定候选 | P2 完成 | 质量增益、证据、状态、边界、warm/cold、RAM、磁盘全部通过并锁定 hash；否则无候选结案 | 已完成（无候选结案） |
| P4 | 工作区外密封 acceptance 一次性决定正式路径 | P3 锁定唯一候选且 receipt 不存在 | 联合 acceptance 与 P1 非回归完成，报告/决定不可覆盖，正式配置原子一致 | 按协议跳过（无候选） |
| P5 | P2.2 最终 manifest、回滚证据、运行文档和审计冻结 | P4 完成，或 P3 无候选按协议终止 | 全量验证、hash、public-demo、P1 fallback、依赖与工作树审计通过 | 已完成 |

## 3. 任务单

### P1-T1 — 冻结 P2.2 评测协议与公开开发基线

- 状态：已完成
- 用户结果：后续修复使用明确、不可随结果改变的质量和性能规则，且复用的已公开开发查询与新的盲验边界清楚分离。
- 范围：新增 P2.2 schema、experiment plan、公开 dev 引用 manifest、阈值、报告 schema 和合成 acceptance fixture；不修改检索实现，不复制或读取任何真实 acceptance。
- 依赖：无
- 设计引用：REQ-005、REQ-006、REQ-007、DEC-007、DEC-009、INV-005、INV-006、INV-007、IF-005、MIG-001
- 最小上下文包：
  - 基线：Git `374801972258a321235d861b60276e7ce71fdb8a`；P1 build `p1-4529453fc01e697b`；P2.1 final manifest 和 dev 报告只读。
  - 必读代码与证据：`evals/p2_1/experiment-plan.yaml`、`artifacts/rag/p1-4529453fc01e697b/reports/p2_1-dev.json`、`src/elden_rag/evaluation/p21_benchmark.py::_quality_eligibility`、`tests/rag/evaluation/test_p2_1_protocol.py`。
  - 按需读取条件：报告字段无法复用时只读取 P2.1 benchmark schema/serializer；需要 P1 非回归阈值时读取 `docs/project/P1-BASELINE.md`。
  - 禁止扩大：不得打开 `evals/p2_1/acceptance.jsonl`，不得生成真实 P2.2 acceptance，不得修改 P1/P2/P2.1 文件、检索代码或正式配置。
- 影响组件：`evals/p2_2/`、P2.2 schema/manifest、benchmark 协议测试。
- 实施约束：P2.1 dev 只按既有 hash 引用为公开调优集；性能门禁保留 warm p95 `138.42 ms` 和真实 process-to-first `2000 ms`；缺硬门禁字段视为失败。
- 验收标准：
  - manifest 能验证 dev 路径/hash、P1 build、schema、阈值、分层和报告版本。
  - 合成 acceptance fixture 覆盖 hash 不匹配、已有 receipt、输出存在和候选未锁定四类拒绝。
  - 常规测试与默认命令没有真实 P2.2 acceptance 路径，也不依赖 P2.1 acceptance 内容。
- 最小验证：P2.2 schema/manifest/合成 fixture 单元测试和旧资产 SHA-256 对账。
- 阶段收尾验证：`evals/p2_2/experiment-plan.yaml`、两个 P2.2 schema、`evals/p2_2/manifest.json` 已绑定；`tests/rag/evaluation/test_p22_protocol.py` 协议测试通过。
- 完成证据：`uv run pytest tests/rag/evaluation/test_p22_protocol.py -q`；P2.2 plan/manifest/schema、公开 dev 引用和外部 acceptance metadata-only 校验通过。
- 阻塞原因：无

### P1-T2 — 建立工作区外 acceptance 保管与一次性访问门禁

- 状态：已完成
- 用户结果：真实 P2.2 盲验文件不会被实现、常规测试或调参过程读取，最终只在候选锁定后消费一次。
- 范围：实现外部路径注入、只保存 hash/count/schema 的密封元数据、访问审计、receipt 原子占位和不可覆盖输出；不创建/查看真实问答内容，不执行检索。
- 依赖：P1-T1
- 设计引用：REQ-006、REQ-007、DEC-009、INV-005、INV-006、IF-006、MIG-001、MIG-004
- 最小上下文包：
  - 基线：P1-T1 的 P2.2 protocol 与 synthetic fixture。
  - 必读代码与证据：`src/elden_rag/evaluation/p21_benchmark.py` 的 acceptance reserve/runner、P1-T1 的 P2.2 manifest 与协议测试。
  - 按需读取条件：Windows 原子文件创建行为不明确时只读取仓库现有 freeze/reservation helper；外部路径泄漏时只检查日志/报告 serializer。
  - 禁止扩大：不得把真实 acceptance 复制进仓库、测试临时目录或 artifact 明细，不得将其内容写入日志，不得要求实现任务读取外部文件。
- 影响组件：P2.2 acceptance runner、外部路径配置、receipt/report 输出规则和 synthetic tests。
- 实施约束：运行前先核对密封 hash/count/schema 与候选锁定 hash，再以 exclusive create 写 receipt；失败必须发生在模型加载和查询执行前；receipt 只记录非敏感 hash/时间/状态。
- 验收标准：
  - 默认环境中真实 acceptance 不可发现；只有显式路径和匹配密封元数据才能进入待运行状态。
  - 同一路径重复调用、已有 receipt、输出存在、hash/count/schema/候选不匹配均拒绝且不执行查询。
  - synthetic fixture 完成全流程测试且不产生可误认的正式 decision。
- 最小验证：外部路径、独占 receipt、拒绝覆盖、日志脱敏和 synthetic one-shot 测试。
- 阶段收尾验证：外部路径、sealed SHA/count/schema、候选锁定、先 receipt 后读取、dev 去重、分层分布和不可覆盖输出规则已由 runner/CLI 实现；`D:\Tools\elden-rag\p2_2-sealed-preparation` 已准备独立保管方工具包，但没有正式 acceptance，故无 receipt。
- 完成证据：`src/elden_rag/evaluation/p22_benchmark.py` 的 `_read_external_acceptance_once`、`_reserve_p22_acceptance` 和 acceptance runner；`test_p22_reservation_is_exclusive_and_does_not_overwrite` 通过。
- 阻塞原因：无；外部 acceptance 仍按设计仅在后续唯一候选锁定后显式提供。

### P2-T1 — 解析长句实体/身份/形态锚点

- 状态：已完成
- 用户结果：用户在自然长句中点名“蕾娜形态”等实体时，系统能明确识别其目标，而不是把整句当作别名或退化成纯词法匹配。
- 范围：实现 Mention Resolver、Planner 内部锚点字段、最长匹配/短词/歧义规则和可审计诊断；不改变外部请求协议，不修改事实数据。
- 依赖：P1-T2
- 设计引用：REQ-001、DEC-001、INV-002、INV-005、IF-001、IF-002
- 最小上下文包：
  - 基线：P1 阶段已冻结协议，现有 QueryPlan 与 ExactRetriever。
  - 必读代码与证据：`src/elden_rag/retrieval/intent.py`、`src/elden_rag/retrieval/planner.py`、`src/elden_rag/retrieval/exact.py::ExactRetriever.retrieve`、Repository alias 读取接口、P2.1 boundary-01/04 dev records。
  - 按需读取条件：别名类型/identity/form 字段不清楚时只读取相关 domain model 和实体 repository 行；歧义状态受影响时读取现有 planner 状态测试。
  - 禁止扩大：不读取真实 P2.2 acceptance，不做模糊模型/LLM 实体链接，不修改 P0 entity/alias 数据，不把 required/forbidden IDs 写入 resolver。
- 影响组件：Planner、Exact/Mention Resolver、QueryPlan 内部模型、相关单元测试。
- 实施约束：规范化后最长优先；同长度不同实体保持歧义；短别名只有完整查询或明确上下文才可硬锚定；每个锚点记录 alias/type/span/confidence/reason。
- 验收标准：
  - 长句中显式“蕾娜”产生 `form_anchor_ids={er:npc:110610}`，不同时锚定 `er:npc:110600`。
  - 普通“菈妮”、重叠别名、短词和同长度歧义保持既有状态或明确歧义，不产生误 hard anchor。
  - 现有 SearchRequest/Response 和 P1 Exact 行为兼容。
- 最小验证：Mention Resolver 表驱动单测、P2.1 boundary-01/04 与 P1 exact/ambiguity 回归。
- 阶段收尾验证：Mention Resolver/Planner/Exact 的 identity/form 分层和实际长句 smoke 已通过；普通身份查询未启用 form 锚点。
- 完成证据：`src/elden_rag/retrieval/mention.py`、`planner.py`、`exact.py`；`test_p22_mention_resolution_distinguishes_identity_and_form` 通过。
- 阻塞原因：无

### P2-T2 — 使折叠与证据展示尊重显式形态

- 状态：已完成
- 用户结果：明确查询某一形态时只看到该形态及其自身证据，普通身份查询仍能看到合法变体。
- 范围：把 QueryPlan 锚点上下文传入折叠/投影，显式 form 时禁止跨 form 折叠和 sibling 展开；不全局移除 identity 折叠。
- 依赖：P2-T1
- 设计引用：REQ-001、REQ-003、DEC-002、INV-003、INV-004、IF-002
- 最小上下文包：
  - 基线：P2-T1 的 form anchor 输出。
  - 必读代码与证据：`src/elden_rag/retrieval/folding.py::fold_candidates`、`src/elden_rag/application/search_service.py` 的 fold/project 路径、`src/elden_rag/evaluation/acceptance.py::ranked_entity_ids`、现有 folding tests。
  - 按需读取条件：variant JSON 兼容受影响时只读取 SearchResponse/ResultView schema 与 API 快照；证据共享来源不清楚时只检查两个 Ranni form 的 repository 记录。
  - 禁止扩大：不通过修改 acceptance 展开逻辑掩盖运行时错误，不改 identity/form 数据，不禁止普通身份查询展示变体。
- 影响组件：folding、SearchService 投影、形态边界/证据测试。
- 实施约束：只有显式 `form_anchor_ids` 启用 sibling suppression；证据始终按实际 entity_id 复核；响应结构保持兼容。
- 验收标准：
  - boundary-01/04 的 forbidden sibling 为 0，目标形态可见且只绑定自身合格证据。
  - 普通身份查询的安全折叠、variant 顺序、base/DLC scope 和分页总数不回归。
  - 评测展开函数无需特殊豁免即可观察正确结果。
- 最小验证：两形态双向、普通身份、DLC/scope、分页和响应契约测试。
- 阶段收尾验证：显式 form 查询按 concrete entity ID 过滤并以 form-specific fold key 展示；普通身份查询仍走旧 identity folding。
- 完成证据：`src/elden_rag/retrieval/folding.py`、`src/elden_rag/application/search_service.py`；P1/P2.1 folding、scope、分页和接口回归通过。
- 阻塞原因：无

### P2-T3 — 用硬锚点与竞争池重建 Hybrid TopK

- 状态：已完成
- 用户结果：可靠精确事实仍优先，Vector 真正能补入 BM25 漏掉的地点/语义候选，不再被完整 P1 列表永久挡在 Top20 外。
- 范围：候选 `admission_class`、hard 原因、BM25/Vector/非硬 Structured 竞争融合、新配置 schema、参数敏感性与原子 P1 fallback；不做性能优化或 Reranker。
- 依赖：P2-T2
- 设计引用：REQ-002、REQ-007、DEC-003、DEC-004、INV-001、INV-002、INV-008、IF-003、MIG-002
- 最小上下文包：
  - 基线：P2-T2 的锚点与形态边界，P2.1 四通道候选。
  - 必读代码与证据：`src/elden_rag/retrieval/hybrid.py::fuse_protected_candidates`、`src/elden_rag/retrieval/fusion.py`、`config/rag/hybrid-p2_1.toml`、`SearchService.search` 四通道编排、P2.1 location-01 逐通道结果。
  - 按需读取条件：Structured hard 判定不明确时只读取对应 QueryPlan filter/relation candidate diagnostics；参数签名实现需要时读取 P2.1 benchmark selection helpers。
  - 禁止扩大：不读真实 P2.2 acceptance，不调整 P1 ranking，不让纯 Vector 成为 hard，不新增模型/后端/参数，不修改 P2.1 config。
- 影响组件：Hybrid config/engine/fusion、候选诊断、SearchService、融合与回退测试。
- 实施约束：hard 只占实际锚点数量；竞争池填充剩余 `output_k`；同实体合并通道证据；tie 以稳定 ID；无行为影响参数从 sweep 删除。
- 验收标准：
  - location-01 的 `er:place:640016` 进入 Top20并具有效 location evidence。
  - Exact/form、显式 Structured、确认关系和所有 scope/PvE/PvP 边界不被 Vector 越级。
  - P2.1 dev 证据契约/状态为 100%，forbidden/boundary 为 0；禁用/故障路径与 P1 一致。
  - 参数报告能解释保留维度的排名变化，等价组合只保留一个代表。
- 最小验证：候选分类/RRF/稳定 tie 单测、location/form/relationship/scope 回归、P2.1 dev correctness-only run。
- 阶段收尾验证：hard anchor/competitive/weak 分层、确定性 RRF、Vector-only 竞争位和 disabled/failure P1 fallback 已回归；未把本次无 manifest 结果宣称为正式 Vector 质量通过。
- 完成证据：`src/elden_rag/retrieval/hybrid.py`、`config/rag/hybrid-p2_2.toml`；`tests/rag/retrieval/test_p22_admission.py` 与 retrieval/storage/interfaces/evaluation 107 项回归通过。
- 阻塞原因：无

### P3-T1 — 把证据补全改成有界批量路径

- 状态：已完成
- 用户结果：结果仍有完整可核验证据，但补证不再因候选数量线性触发大量数据库往返。
- 范围：Repository 批量 chunks/结构化读取、`get_evidence_many` 接入、按排名分批补证、build-scoped 有界缓存和读取诊断；不改变证据契约或事实数据。
- 依赖：P2-T3
- 设计引用：REQ-003、REQ-004、DEC-005、INV-004、INV-008、IF-004
- 最小上下文包：
  - 基线：P2 正确性通过后的稳定候选顺序。
  - 必读代码与证据：`src/elden_rag/retrieval/evidence_hydrator.py::hydrate/_supplemental_ids`、`src/elden_rag/storage/repository.py::get_evidence_many/chunks_for_entity`、`src/elden_rag/application/search_service.py` 的 hydration 调用。
  - 按需读取条件：缺结构化批量能力时只读取 facts/stats/acquisitions/relations 的 Repository 查询；缓存占用异常时读取现有 cache/config 模式。
  - 禁止扩大：不预加载完整专有文本到日志/报告，不取消严格证据复核，不用无限 limit，不改变 SQLite schema 所有权。
- 影响组件：ReadOnlyRepository、Evidence Hydrator、SearchService hydration 调度、证据/性能测试。
- 实施约束：输入 IDs 去重且有上限；按排名小批次推进直到补足 output_k；缓存键绑定 build/entity/contract/scope；请求返回前再次复核。
- 验收标准：
  - 代表 50 候选查询不再产生 50 次 `chunks_for_entity` 和逐 evidence 查询；SQLite 调用次数受批次数常量约束。
  - 优化前后所有合格 evidence IDs、缺证剔除、scope 与关系结果一致。
  - cache 命中/未命中、批次数、读取行数可观测且无跨 build/entity/scope 串用。
- 最小验证：批量 Repository、Hydrator 等价/N+1 上限/cache 隔离测试和代表查询剖析。
- 阶段收尾验证：Repository、Evidence Hydrator、SearchService 已接入有界批量实体/chunk/结构化/evidence 读取和 build-scoped cache；实际候选性能仍须以匹配 manifest 运行。
- 完成证据：`src/elden_rag/storage/repository.py`、`src/elden_rag/retrieval/evidence_hydrator.py`；批量/证据契约与 P1/P2.1 回归通过。
- 阻塞原因：无

### P3-T2 — 预计算 NumPy 过滤与 Structured 查询索引

- 状态：已完成
- 用户结果：向量和结构化通道不再每次扫描全部 payload/事实行，且返回结果与原语义完全一致。
- 范围：NumPy mask/row index、按过滤密度选择点积路径、Structured 不可变索引、manifest/hash 与等价对账；不改变候选排序协议。
- 依赖：P3-T1
- 设计引用：REQ-004、DEC-006、DEC-010、INV-007、INV-008、MIG-003
- 最小上下文包：
  - 基线：P3-T1 批量证据路径，冻结 NumPy vector manifest。
  - 必读代码与证据：`src/elden_rag/storage/vector_store.py::NumpyVectorQueryStore.search`、NumPy sidecar builder/manifest、`src/elden_rag/retrieval/structured.py::StructuredRetriever.__init__/retrieve`、现有 vector/structured tests。
  - 按需读取条件：filter 字段映射缺失时只读 payload builder；全矩阵与过滤矩阵阈值需要时只在 synthetic/公开 dev 上做有界 microbenchmark。
  - 禁止扩大：不优化 Qdrant、不更改向量或事实、不新增远程/数据库服务、不以近似 ANN 改变 TopK。
- 影响组件：NumPy query store/sidecar、StructuredRetriever、manifest、等价与性能测试。
- 实施约束：mask 与索引绑定 build/point ordering/hash；并列稳定 ID；打开时校验；语义不一致拒绝启用新路径。
- 验收标准：
  - 固定和随机过滤组合的 TopK/score/tie 与逐行 brute-force 参考一致。
  - Structured 的候选、分数、evidence、reason 与旧实现逐项一致。
  - 查询阶段不再遍历全部 payload/facts/acquisitions/stats；分段耗时显著下降并写入报告。
- 最小验证：过滤属性组合、空/full mask、tie/hash mismatch、Structured 等价测试与公开 dev microbenchmark。
- 阶段收尾验证：P2.2 NumPy manifest/schema/filter-index 版本化路径和 Structured immutable row index 已接入；旧 P2.1 manifest/测试保持可读。
- 完成证据：`src/elden_rag/storage/vector_store.py`、`src/elden_rag/retrieval/structured.py`；NumPy/Qdrant 对账及过滤回归通过。
- 阻塞原因：无

### P3-T3 — 修复真实 cold 测量并选择本地 Embedding runtime

- 状态：已完成（未运行候选 cold）
- 用户结果：性能报告反映真实启动到首结果时间，模型完全离线；只有满足质量和 2 秒 cold 的本地运行时才可能进入正式候选。
- 范围：子进程 cold harness、阶段/RSS/磁盘指标、`local_files_only`、SentenceTransformer/ONNX FP32/可选 INT8 三条预登记路径对比和向量协议处理；不运行 acceptance。
- 依赖：P3-T2
- 设计引用：REQ-004、REQ-005、REQ-008、DEC-007、DEC-008、INV-008、INV-009、IF-005、MIG-003
- 最小上下文包：
  - 基线：P3-T2 的优化完整路径和 P2.2 benchmark schema。
  - 必读代码与证据：`src/elden_rag/retrieval/embedding.py::SentenceTransformerEmbeddingAdapter`、`src/elden_rag/evaluation/p21_benchmark.py::_benchmark_backend/_quality_eligibility`、当前 model/vector manifest、P2.1 cold/warm 诊断。
  - 按需读取条件：仅在 SentenceTransformer 仍超 cold 时读取当前环境可用 ONNX 导出/运行接口；输出有漂移时读取 embedding cache builder 以版本化重建向量。
  - 禁止扩大：不联网、不换模型、不海选运行时、不以常驻预热替代 cold、不只替换 query encoder、不读真实 P2.2 acceptance。
- 影响组件：Embedding adapter/可选 runtime、benchmark、P2.2 vector protocol/cache、依赖组和性能测试。
- 实施约束：至少 5 次全新进程；cold 覆盖 repo/model/store/service/首请求；ONNX/INT8 必须先过 embedding/Top20 parity，输出不等价则重建完整文档向量并新建 manifest。
- 验收标准：
  - 本地缓存存在时无网络请求；缺本地模型立即给出稳定错误并回退 P1。
  - 报告完整区分 process-to-first、startup-to-ready、first-after-ready、warm p50/p95 和阶段耗时。
  - 所选 runtime 每次 cold `<=2000 ms`，完整 warm p95 `<=138.42 ms`，质量/边界不低于 P2 阶段；无合格 runtime 则不得锁定候选。
- 最小验证：local-only/缺模型测试、runtime parity、子进程计时 schema、5 次 cold 与公开 dev warm benchmark。
- 阶段收尾验证：`local_files_only`、缺模型稳定错误、5 个独立进程 cold worker、Repository/model/vector backend/SearchService/first request 分阶段字段已实现；匹配 manifest 已生成，真实 cold 最差约 `7.44 s`，峰值 RSS 约 `0.64 GiB`，索引工作盘约 `0.032 GiB`。
- 完成证据：`src/elden_rag/retrieval/embedding.py`、`src/elden_rag/evaluation/p22_benchmark.py::_cold_processes`；合成 5-sample cold gate 测试通过。
- 阻塞原因：无候选运行条件，不是实现阻塞。

### P3-T4 — 运行 dev 联合门禁并锁定唯一候选

- 状态：已完成（无候选结案）
- 用户结果：得到一个绑定代码、配置、模型、向量和资源证据的唯一候选，或得到明确的“无候选、保持 P1”结论。
- 范围：只运行公开 P2.1 dev 及 P1 非回归；汇总正确性、质量、性能、资源和参数签名；生成不可覆盖的 P2.2 dev selection；不读取 acceptance。
- 依赖：P3-T3
- 设计引用：REQ-002、REQ-003、REQ-004、REQ-005、REQ-007、DEC-004、DEC-010、INV-001、INV-005、IF-005、MIG-002、MIG-003
- 最小上下文包：
  - 基线：P3-T3 的候选 runtime、P2.2 config/manifest 和全部优化路径。
  - 必读代码与证据：`evals/p2_2/experiment-plan.yaml`、公开 dev 引用 manifest、P2.2 benchmark/selection、候选 config/vector/runtime manifest。
  - 按需读取条件：失败时只读取对应公开 dev per-query 或分段 timing；hash 不一致时只读取对应 manifest 生成路径。
  - 禁止扩大：不得打开外部 acceptance，不增加参数/模型/后端，不放宽阈值，不根据未知验收调参。
- 影响组件：P2.2 dev report/selection、锁定 config 与 manifests。
- 实施约束：先正确性、再性能/资源；全部门禁合取；参数等价组合折叠；唯一候选 hash 后禁止修改运行契约。
- 验收标准：
  - Macro MRR 或 Recall@20 相对同次 P1 增益 `>=0.03`，证据/状态 100%，forbidden/boundary 为 0。
  - warm p95 `<=138.42 ms`，5 次 cold 每次 `<=2000 ms`，RAM/磁盘不超协议。
  - P1 冻结指标/边界/引用不下降；selection 唯一并绑定代码/config/model/vector/dev/report hash。
  - 任一门禁失败时 `selected=null`，正式 profile 不变，并直接进入 P5 未准入结案。
- 最小验证：dev-only 防泄漏、联合门禁计算、参数签名、选择确定性和 hash round-trip 测试。
- 阶段收尾验证：`build-vector-p2-2` 生成 SHA-256 为 `4bcf63247591214c07085f70cfd1c82793c994c56cfdb66a4ae1ec76f58307eb` 的 13,988×512 NumPy manifest；`benchmark-hybrid-p2-2 --split dev` 仅读取公开 P2.1-dev 32 条。9 个注册组合折叠为 3 个候选，质量增益通过，但 2 条证据契约、warm p95 与 cold 门禁失败，报告明确 `candidate_count=3`、`eligible_count=0`，未读取 acceptance。
- 完成证据：`artifacts/rag/p1-4529453fc01e697b/reports/p2_2-dev.json`；dev report 的 `acceptance_used=false`、`formal_config_enabled=false`、selection 为空。
- 阻塞原因：无；按 fail-closed 规则进入 P5 保留 P1。

### P4-T1 — 执行一次性 P2.2 acceptance 并原子决定正式路径

- 状态：按协议跳过（无候选）
- 用户结果：通过一次可信盲验明确获得“启用 Hybrid”或“继续使用 P1”的最终决定。
- 范围：接收用户/独立保管方提供的外部 acceptance 路径，验证密封元数据和候选 hash，创建 receipt，执行一次 P2.2/P1 对照并写不可覆盖 report/decision；不调参、不修复。
- 依赖：P3-T4
- 设计引用：REQ-006、REQ-007、DEC-007、DEC-009、INV-001、INV-005、INV-006、IF-006、MIG-002、MIG-004
- 最小上下文包：
  - 基线：P3 唯一候选 selection/hash；P1-T2 的外部 acceptance 门禁；正式 profile 当前为 P1。
  - 必读代码与证据：P2.2 sealed metadata、selection、one-shot runner、P1 baseline manifest、正式 profile loader。
  - 按需读取条件：运行中断只读取 receipt 状态和临时原子输出；门禁失败只读取本次 report 计算，不打开实现代码修复。
  - 禁止扩大：不得改变参数/代码/阈值、重跑 acceptance、覆盖 receipt/report/decision、复制套件内容、启用 Reranker。
- 影响组件：P2.2 acceptance receipt/report/decision、正式 profile。
- 实施约束：先 exclusive receipt 再加载 suite/模型；同一进程执行 P1 对照；质量、边界、性能、资源与 P1 非回归原子判定；失败保持 P1。
- 验收标准：
  - Macro MRR 或 Recall@20 增益 `>=0.03`，证据/状态 100%，forbidden/boundary/关系/PvP 错误为 0。
  - P1 name Recall@5、overall Recall@20、引用和边界不低于冻结值；warm/cold/RAM/磁盘全部通过。
  - 重复调用在模型/查询前拒绝；report/decision 不包含外部路径或验收原文；正式配置与 decision 原子一致。
- 最小验证：运行前 hash/receipt/output 只读核验，以及一次正式冻结运行。
- 阶段收尾验证：未满足唯一候选前置条件，故不创建 receipt、不读取外部 acceptance、不执行 acceptance 查询；正式 profile 保持 P1。
- 完成证据：P2.2 final report 的 `acceptance_executed=false`、`receipt_created=false`；CLI 对 acceptance 缺少 selection/sealed metadata 时 fail-closed。
- 阻塞原因：按协议跳过；若后续有候选，仍需工作区外密封 acceptance 才能启动 P4。

### P5-T1 — 冻结 P2.2、回滚证据与最终审计

- 状态：已完成
- 用户结果：获得可复现、可回滚且如实说明采用/未采用的 P2.2 最终基线，不留下半启用状态。
- 范围：final report/manifest、配置/索引/模型/runtime/report hash、回滚演练、README/eval 文档、全量验证和设计漂移审计；不新增功能。
- 依赖：P4-T1；或 P3-T4 以 `selected=null` 结束
- 设计引用：REQ-007、REQ-008、DEC-008、DEC-010、INV-001、INV-006、INV-007、INV-009、MIG-002、MIG-003、MIG-004
- 最小上下文包：
  - 基线：P4 decision，或 P3 无候选结论；P2.2 manifests；正式 profile。
  - 必读代码与证据：P2.2 selection/acceptance/decision（若存在）、正式配置、P1 fallback tests、public-demo tests、freeze helper、README/evals 文档。
  - 按需读取条件：manifest mismatch 时只读对应产物生成路径；依赖泄漏时读取安装组和 import graph；旧 hash 变化时停止并定位重叠文件。
  - 禁止扩大：不读取外部 acceptance 原文、不重跑 acceptance、不下载/实现 Reranker、不清理旧或用户改动。
- 影响组件：P2.2 final report/manifest、运行与评测文档、正式 config、执行台账。
- 实施约束：历史不可覆盖；final manifest 绑定传递依赖；失败/未准入明确记录 P1；成功也保留一键禁用和坏依赖回退。
- 验收标准：
  - 正式 profile 与 decision 一致；关闭/损坏 Hybrid 恢复 P1，未准入时始终保持 P1。
  - P2.2 final manifest 可只读复核，P0/P1/P2/P2.1 hash 不变，public-demo 和日志无私有内容。
  - Reranker、远程服务和 Qdrant 正式候选均未进入；可选 runtime 不污染基础 P1 安装。
  - 全量测试、锁文件、环境同步预检、语法、文档和工作树审计通过。
- 最小验证：freeze 幂等/不可覆盖、manifest、P1 fallback、public-demo、可选依赖隔离和旧资产 hash。
- 阶段收尾验证：已执行 `freeze-p2-2`，生成不可覆盖 P2.2 final report/manifest；冻结内容明确 formal profile=p1、Hybrid=false、Reranker=false、acceptance 未执行，并保留 P1 build/database/chunks SHA。
- 完成证据：`artifacts/rag/p1-4529453fc01e697b/reports/p2_2-final.json`、`artifacts/rag/p1-4529453fc01e697b/p2_2/p2_2-final-manifest.json`；冻结命令幂等通过。
- 阻塞原因：无

## 4. 阶段完成证据

| 阶段 | 完成证据 |
|---|---|
| P1 | `evals/p2_2/` 协议/manifest、合成 fixture、runner/CLI 与协议测试；旧资产 SHA 对账通过 |
| P2 | Mention/form、folding、hard-anchor competitive fusion；全量回归通过，P1 fallback 保持 |
| P3 | 批量 Hydrator、Structured/NumPy 索引、local-only/cold harness；匹配 manifest 与真实 dev/cold 已运行，3 个候选均未通过联合门禁 |
| P4 | 按协议跳过：无唯一候选、无外部 acceptance、无 receipt/decision |
| P5 | `p2_2-final.json`、`p2_2-final-manifest.json`；正式 profile 继续 P1 |

## 5. 最终审计

- 审计状态：已完成（无候选结案）
- 审计范围：设计 ID 覆盖、形态边界、融合语义、证据批量与缓存、性能/资源/冷启动、评测隔离、P1 非回归、安全与数据、兼容与回滚、依赖、设计漂移、文档和工作树
- 审计证据：匹配 P2.2 vector manifest、`p2_2-dev-4bcf6324-r2.json` 及对应 final report/manifest；`uv run elden-rag --help`；全量回归；`compileall`、`uv lock --check` 与 `uv sync --dry-run`；freeze 幂等；P1 build/database/chunks/config SHA 对账。真实 P2.2 acceptance 未被读取。

## 6. 执行规则

1. 本次用户请求已授权 P2.2 实施；正式 acceptance 仍受外部密封输入和唯一候选前置条件约束。
2. 任何时刻最多一个任务单执行；每个任务完成后写回证据并重新生成下一执行包。
3. 先校验设计契约指纹，再加载当前任务单、对应设计 ID 和最小上下文包；不得读取完整设计或仓库。
4. 只启动依赖与阶段门禁已满足的编号最小任务单，不提前实施后续任务。
5. 失败时记录阻塞与恢复条件，不越过依赖；dev/acceptance 失败不得通过放宽阈值或重跑修复。
6. 任务和阶段均需验证证据；最终阶段后必须完成最终审计。
7. 任务拆分、顺序和上下文调整可原位更新台账；实质设计变化返回 my-discuss-design 重新确认，再由 my-design-change 成文、批准和绑定。
8. 聊天记录不能替代台账；不得假定发生过上下文压缩。
9. 真实 P2.2 acceptance 只允许 P4-T1 读取；其他任务即使路径可见也必须停止，不得打开或复制。
10. 模型、工具和缓存使用 `D:\Tools` 或版本化 artifact 路径；未经用户另行批准不得引入远程服务或修改完整专有数据。

## 7. 批准

- 批准人：用户（本次“依照实际文档完成 P2.2”实施请求）
- 批准状态：已批准
- 实施授权：已授权
- 残余风险：匹配 P2.2 向量 manifest 已具备，但真实 dev 的 3 个候选均因证据、warm 与 cold 联合门禁失败；因此正式 profile 保持 P1，P4 不得启动。工作区外仅准备了独立保管方工具包，未制作、读取或执行正式 acceptance。

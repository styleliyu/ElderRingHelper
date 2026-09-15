# P2.5 Hybrid Repair

## 1. 状态与目标

P2.5 是独立于 P2.4 的修复阶段。P2.4 的参数、候选和一次性控制验收结果保持冻结；P2.4 暴露的失败样本只降级为本阶段的 regression/dev 输入，不得重新作为 P2.4 验收集运行。

目标是修复三类已经由证据定位的问题：

1. 地点语义召回不能因为地点类型过滤过早而错过目标 chunk。
2. 关系意图同时命中两个端点时，响应必须携带对应的 confirmed relation evidence。
3. 向量只能补充召回；精确、结构化和可靠多关键词 P1 锚点不能被挤出 Top20。

正式路径在本阶段及独立 sealed acceptance 完成前继续使用 P1。P2.5 配置是显式 opt-in 的实验配置，`enabled = false`。

## 2. 非目标与冻结边界

- 不修改 P2.4 的配置、参数、候选选择、控制验收报告或 sealed 输入。
- 不读取、复制或重跑 P2.4 的 16 条控制集来形成 P2.5 通过结论。
- 不在验收集上调参，不引入 Reranker、远程推理或新的生产依赖。
- 不改变公开演示路径的 P1/PUBLIC 数据边界。
- 不改变 Chunk、关系表或向量模型；地点修复只改变查询时的类型过滤时机。

## 3. 修复契约

### 3.1 地点召回

地点意图且 P2.5 开关打开时，VectorStore 先在已验证的 scope、stat-context 和 public 边界内检索语义 Top200，暂不传入 `entity_types=("location",)`。返回的 payload records 再执行地点类型谓词。候选必须保留：

- `vector_rank` / `vector_chunk_rank`：目标 chunk 在未按实体类型裁剪的语义结果中的名次；
- `vector_top_k` 和实际返回数；
- `vector_entity_type_filter = "post_filter"`；
- 请求的实体类型。

非地点意图和所有旧配置继续使用原有的 filter-before-search 行为。scope、stat-context、public-only 不是本修复的后置过滤对象。

### 3.2 关系证据补全

关系意图先运行既有 P1 exact/structured/BM25 路由。若 raw 结果中出现关系的两个端点，P2.5 查询服务向只读关系表查询同时属于该端点集合的 `confirmed + direct_fact` 行，并为两个端点各追加一个 structured relation candidate。追加候选必须记录：

- `relationship_ids`；
- `required_relationship_ids`；
- `relation_endpoints`；
- `confirmed_relation = true`。

EvidenceHydrator 对 `required_relationship_ids` 采用全量满足语义：确认关系行缺失、类型不符、来源缺失或未通过 scope/public 校验时，候选被拒绝。关系 ID 会进入水合和响应投影，而不是只把人物实体放入结果。

### 3.3 融合保护

P2.5 使用 `hard_anchor_competitive`：

- exact/entity/form 命中、确认关系和显式结构化事实为 hard anchor；
- acquisition/theme/structured-filter/location 的确定性 structured P1 路由为 hard anchor；
- multi-keyword 的 BM25 候选在覆盖全部关键词，或至少覆盖约 2/3 且不少于两个查询词时为 hard anchor；
- 其余 BM25、非硬 structured 和 vector 候选进入 competitive RRF；
- hard anchor 先排序并占据输出前部，同一实体的竞争通道只补充 provenance；competitive 池填充剩余槽位；最终结果严格不超过 20 条。

因此向量可以补回地点或语义实体，但不能把可靠 P1 锚点挤出 Top20。该保护不是把所有词法噪声固定在前面；只有可验证的硬锚点受到保护。

## 4. 评测隔离

`evals/p2_5/dev.jsonl` 是新的公开 dev。它包含带 `sample_class = exposed_regression` 的失败样本，以及未在 P2.4 控制集中暴露的 `new_dev` 变体。它只用于修复回归、公开 dev 质量门和参数不变的性能门禁。

P2.5 的正式 gate 必须在 dev 和性能门禁完成后，使用此前未暴露、与 dev/query-equivalence 不重叠的外部 sealed acceptance。sealed 文件只在运行时由明确路径、SHA-256、schema hash 和记录数绑定；仓库不保存其路径、内容或结果。没有该独立运行证据，不得启用正式 Hybrid。

## 5. 验证标准

- P2.5 regression/dev：所有 required entity 在 Top20，关系样本对每个端点均有指定 confirmed relation evidence，边界错误和状态错误为零。
- P1 non-regression：冻结 P1 acceptance 的精确、结构化、多关键词硬锚点和边界结果不下降；向量只能增加结果，不能让可靠 P1 目标离开 Top20。
- 性能：固定 3 个独立 warm 样本和 5 个独立 cold 样本，检查 stage coverage、timing integrity、warm p95、cold 首请求、峰值内存和工作区磁盘；样本不足时 fail closed。
- 最终 acceptance：只接受新的独立 sealed 输入；失败时正式 profile 保持 P1。

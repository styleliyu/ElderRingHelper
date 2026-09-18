# 当前项目参数与状态

> 快照日期：2026-09-17。正式运行以仓库配置为准；`artifacts/` 下报告与 build 是本机可复现证据，不进入 Git。

## 当前结论

- 正式检索路径是 **P1**：精确、结构化、BM25 三通道，可解释、只读、无远程服务。
- P2.4 已通过公开 dev 与稳定性能门禁；P2.5 修复候选的公开 dev、性能门禁和所有者认可的自编补充挑战均已通过，整体测试记为通过。独立 sealed acceptance 经所有者豁免且未执行；`enabled=false`，正式路径尚未切换。
- Reranker 为 `backend=none`、`max_candidates=0`，未触发；P3 的 Answer/Evidence 契约、64 条冻结答案评测和公开演示已完成。P4–P6 现已完成统一只读门面、MCP stdio/HTTP、schema v2 类型化详情、机械数据、双向制作链、有界关系图和新 Web UI；旧 REST、schema v1 与 Demo 均保留并通过组合回滚。`public-demo` 仍严格受仓库发布清单约束。真实托管 Provider 未实现，也不属于已完成阶段的退出门禁。
- P8 的 P1–P3 已完成：schema v2 新增 1,069 个规范位置/区域/召唤实体、998 条区域与骨灰召唤事实及 19 条显式数据问题；战技关系现区分单一默认/生效槽位与兼容候选，制作关系提供 available/empty/restricted/unavailable/error 五态，真实空态不会渲染制作区。名称/别名检索增加可关闭且有候选上限的容错通道，固定优先级保证精确官方名优先，跨通道实体和问答证据在分页/预算前去重并合并来源；P3 开发门禁的精确 Hit@1 为 1.0、错拼 Hit@1 为 0.8571、误报/截断/重复均为 0，暖态 p95 为 12.684 ms。原始参数只读保留，结构化结果保持 `local_only`，未进入 chunks/FTS。P8 P4 的仓库实现也已完成：提示词分层且保留旧构建器回退，会话级 BYOK 使用 HttpOnly/Secure Cookie 与服务端易失存储，设置并入问答页；受保护 `local-full` 的 Compose、HTTPS/Basic Auth/noindex 和回滚手册已落地。目标 Linux 主机实机验收与 VERIFY-004 仍待单独部署授权。

## 工程与数据边界

| 项目 | 当前值 |
|---|---|
| Python | `>=3.11,<3.12` |
| 包版本 | `elden-rag 0.1.0` |
| 包管理/构建 | uv + Hatchling |
| 正式冻结构建 | `p1-4529453fc01e697b` |
| SQLite | `artifacts/rag/{build_id}/knowledge.sqlite3`，运行期只读 |
| 本地完整数据 | `local-full`，只读环境变量 `ELDEN_RAG_DATA_ROOT`，允许本地专有文本 |
| 公开演示数据 | `public-demo`，只读仓库内 `demo/public_data/release-manifest.json`，禁止专有文本 |
| 详情投影 | `artifacts/detail-v2/` 下独立 schema v2 build；不修改 RAG/schema v1 build |
| MCP | 只读 stdio 与 `/mcp` Streamable HTTP；配置可独立关闭 |
| Web UI | `web/` 源码；生产 build 位于忽略的 `web/dist/`，缺失时回退旧入口 |
| 默认依赖组 | `dev`、`vector`；重跑模型 benchmark 才使用 `benchmark`，ONNX 使用独立 `onnx` 组 |

`local-full` 与 `public-demo` 不继承、不互相回退。本机数据、模型、报告、工具缓存、密钥和 `*.local.toml` 均不提交。

## P1 正式检索参数

| 类别 | 当前值 |
|---|---|
| 召回通道 | `exact`、`structured`、`bm25` |
| 中文 FTS 候选 | `cjk-bigram-v1` |
| SQLite tokenizer | `unicode61 remove_diacritics 0`，标题进入索引 |
| BM25 最大扫描行 | `200` |
| 基准 TopK | `20` |
| FTS 基准重复 | cold `1` 次，warm `5` 次 |
| 默认数值语义 | `shared` + `pve`；只有显式请求才读取 `pvp` |

主要字段权重：精确中文/英文名 `100`，普通别名 `95`，形态别名 `92`，共享身份别名 `90`，证据别名 `88`；结构化主题/关系约 `80–84`，获取位置 `80`，默认数值 `78`；BM25 标题/正文为 `2.0/1.0`。最终融合特征以 exact match `1000`、all terms `900`、direct relation `300`、co-occurrence relation `100` 为主。完整值见 [`../../config/rag/ranking.toml`](../../config/rag/ranking.toml)。

P1 最终复验指标：名称 Recall@5 `1.0000`、综合 Recall@20 `0.9831`、Macro MRR `0.9718`、引用覆盖 `1.0000`；参考机器 cold first query `478.69 ms`、warm p95 `51.53 ms`，6 类边界计数均为 `0`。这些指标来自 64 条冻结 acceptance，不用于 P2 调参；历史 P1 基线及当时性能仍保留在 `P1-BASELINE.md`。

## 切分参数

| 文本类型 | 当前值 |
|---|---|
| 原子记录 | 最大 `800` 字符，重叠 `80` 字符 |
| 对话场景 | 场景后缀 `3` 位；每块最多 `8` 条消息、`320` 字符；重叠 `1` 条消息 |
| 发布属性 | `publicly_releasable=false`，由后续内容边界决定是否公开 |

完整值见 [`../../config/rag/chunking.toml`](../../config/rag/chunking.toml)。

## P2.4 实验 Hybrid 参数

| 类别 | 当前值 |
|---|---|
| 状态 | `enabled=false`，正式 profile 仍为 P1 |
| 融合 | RRF，`rrf_k=60` |
| 通道抓取/输出 | `fetch_k=20`，`vector_search_k=200`，`output_k=20` |
| 通道权重 | structured/bm25/vector 均为 `1.0` |
| 保护通道 | exact/structured/bm25 |
| 向量后端 | `numpy_mmap_sidecar`，13,988 × 512 |
| 准入模式 | `hard_anchor_competitive` |
| Embedding | `BAAI/bge-small-zh-v1.5` 固定 revision，512 维；本地 FP32 ONNX runtime |
| 防护 | 空查询与歧义查询跳过向量；仅 6 类语义意图允许向量召回 |
| 证据 | 请求内批量补全并复用，不跨请求/构建/profile 缓存 |
| 诊断 | `stage_timing=true`，只影响诊断，不影响排名 |

公开 dev 共 32 条、8 个分层，每层 4 条。P2.4 质量结果为 Macro MRR `0.86744`（相对同次 P1 `+0.15621`）、Recall@20 `1.0`（`+0.07407`），证据合规/状态准确率 `1.0`，forbidden/boundary `0`。三个独立 warm 进程最差 p95 `122.925 ms <= 138.42 ms`；五个独立 cold 进程最差 `1496.999 ms <= 2000 ms`；峰值 RAM `0.2471 GiB`、工作盘 `1.1601 GiB`，均低于 `8/6 GiB` 门槛。

上述结果只授权准备外部 sealed metadata。2026-09-15 所有者授权的非独立 16 条控制验收虽获得 MRR `+0.21190`、Recall@20 `+0.07143`，但出现 2 条证据契约失败、1 条关系边界错误，并使冻结 P1 acceptance 的 MRR 从 `0.97175` 降至 `0.92114`、Recall@20 从 `0.98305` 降至 `0.96610`。该运行明确不属于独立 F5，且门禁自身失败；配置不得启用。完整参数、失败样本和报告绑定见 [`../../config/rag/hybrid-p2_4.toml`](../../config/rag/hybrid-p2_4.toml) 与 [`../changes/p2-4-hybrid-warm-path/EXECUTION.md`](../changes/p2-4-hybrid-warm-path/EXECUTION.md)。

## P2.5 Hybrid Repair（整体测试已通过，sealed 已豁免）

P2.5 已作为独立阶段建立，不能称为 P2.4 修补。P2.4 已暴露的失败样本已降级为 `evals/p2_5/dev.jsonl` 的 `exposed_regression`，并加入此前未暴露的 `new_dev` 变体；P2.4 的 16 条控制集仍标记为 `loaded=false`、`rerun=false`、`reusable=false`。新配置 [`../../config/rag/hybrid-p2_5.toml`](../../config/rag/hybrid-p2_5.toml) 默认关闭，正式路径仍为 P1。

当前修复覆盖三处：地点意图的语义 Top200 后置地点类型过滤、两个关系端点命中后的 confirmed direct relation evidence 补全，以及 hard-anchor competitive 融合保护；同时为多关键词获取关联增加了结构化字段索引。精确、结构化和可靠多关键词词法目标受保护，向量只竞争剩余槽位。新的公开 dev 已通过 `16/16`，P1 非回归 Recall@20 与冻结基线同为 `0.98305`；固定 3 warm/5 cold 性能门禁也通过，最差 warm p95 `129.042 ms`、最差 cold 首结果 `1438.540 ms`；16 条自编补充挑战的 Recall@20、证据契约和状态准确率均为 `1.0`，边界与关系错误为 `0`。项目所有者据此将 P2.5 整体测试记为通过，并豁免独立 sealed acceptance。sealed 未执行、未生成 receipt/report；正式 Hybrid 是否启用仍是单独决策，当前保持 P1。执行入口与绑定见 [`../changes/p2-5-hybrid-repair/EXECUTION.md`](../changes/p2-5-hybrid-repair/EXECUTION.md)。

## 评测与下一步

| 集合 | 记录数 | 用途 |
|---|---:|---|
| P1 dev | 96 | P1 配置选择 |
| P1 acceptance | 64 | 已冻结的 P1 验收 |
| P2 dev / acceptance | 32 / 16 | 初始 P2 Hybrid 对比与一次性验收 |
| P2.1 dev / acceptance | 32 / 16 | P2.1 原协议资产；后续版本只复用 dev，不复用 acceptance |
| P2.5 dev / 自编补充挑战 | 16 / 16 | 两套质量测试与性能门禁均通过；独立 sealed 经所有者豁免、未执行 |
| P3 dev | 6 | 结构化答案生成开发场景；不固定完整自然语言措辞 |
| P3 acceptance | 64 | 引用、不确定性、冲突、故障和结构化降级门禁；synthetic/public-safe |

P3 冻结 acceptance 的 64 条案例全部通过：事实 claim 引用覆盖率 `1.0`、无证据陈述 `0`、状态/置信度/检索状态/错误阶段准确率均为 `1.0`；28 条成功 claim 已逐条对照合成证据，未支持 claim 为 `0`。结果绑定 fixture build `p3-acceptance-fixture-v1`、provider `p3-acceptance-fake` 与逐查询本地报告，详见 [`../evaluation/P3-FINAL.md`](../evaluation/P3-FINAL.md)。

P1–P6 设计执行与最终审计已经完成，不再等待外部 sealed 输入。通过测试的 P2.5 Hybrid 是否切换为正式 profile 仍是单独产品决策；在收到明确启用授权前继续保持 P1。真实托管 Provider、更多资料映射和事件还原均属于后续独立设计，不计入现有能力。

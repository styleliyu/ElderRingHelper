# 当前项目参数与状态

> 快照日期：2026-09-14。正式运行以仓库配置为准；`artifacts/rag/` 下报告是本机可复现证据，不进入 Git。

## 当前结论

- 正式检索路径是 **P1**：精确、结构化、BM25 三通道，可解释、只读、无远程服务。
- P2.4 是当前唯一通过公开 dev 与稳定性能门禁的 Hybrid 候选，但 `enabled=false`；外部 sealed acceptance 尚未创建或执行，不能切换正式路径。
- Reranker 为 `backend=none`、`max_candidates=0`，未触发；P3 自然语言答案生成尚未接入。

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

P1 冻结验收指标：名称 Recall@5 `1.0000`、综合 Recall@20 `0.9831`、Macro MRR `0.9633`、引用覆盖 `1.0000`；参考机器 cold first query `420.60 ms`、warm p95 `69.21 ms`。这些指标来自 64 条冻结 acceptance，不用于 P2 调参。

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

上述结果只授权准备外部 sealed metadata。P2.4 acceptance 未执行、无 receipt，配置不得启用。完整参数和报告绑定见 [`../../config/rag/hybrid-p2_4.toml`](../../config/rag/hybrid-p2_4.toml) 与 [`../changes/p2-4-hybrid-warm-path/EXECUTION.md`](../changes/p2-4-hybrid-warm-path/EXECUTION.md)。

## 评测与下一步

| 集合 | 记录数 | 用途 |
|---|---:|---|
| P1 dev | 96 | P1 配置选择 |
| P1 acceptance | 64 | 已冻结的 P1 验收 |
| P2 dev / acceptance | 32 / 16 | 初始 P2 Hybrid 对比与一次性验收 |
| P2.1 dev / acceptance | 32 / 16 | P2.1 原协议资产；后续版本只复用 dev，不复用 acceptance |

当前下一步不是继续调参，而是由独立保管方准备 P2.4 sealed metadata，并在另行授权后执行一次性 acceptance。若不执行，系统保持 P1；若执行失败，同样保持 P1。P3 可以在保留该回退边界的前提下继续设计供应商无关的答案层。

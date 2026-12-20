# 检索评测资产

## v0.2.11 本地发布报告

从仓库根目录执行 `uv run --locked --group onnx python scripts/release_metrics.py`，按本机私有结果核对[指标页](../docs/METRICS.md)与[固定摘要](../docs/archive/releases/v0.2.11/REPORT.json)。依赖和历史结果边界见[交付记录](../docs/archive/releases/v0.2.11/EXECUTION.md)。不要将已曝光题重新标为盲测。

## v0.2.10 双库回归

见[验收与复现](../docs/archive/releases/v0.2.10/EXECUTION.md)。使用锁定的 onnx 依赖组。[扩展回放](v0.2.10/expanded.json)与[独立评分](v0.2.10/holdout.json)分列。独立题已曝光，再跑仅作回归。题目、结果与私有数据保留在本机。

## v0.2.9 检索性能对照

[复现步骤](../docs/archive/releases/v0.2.9/EXECUTION.md)沿用 v0.2.8 的输入与题集锁。ELDEN_RAG_BENCHMARK_ROOT 仅供带匹配预建纠错索引的隔离副本使用。scripts/compare_search_responses.py 比对完整业务响应，已曝光题仅用于回放。

## v0.2.8 本地基线

统一入口为 `uv run --locked python -m elden_rag.evaluation.baseline --help`。参阅[实际结果、限制与复现命令](../docs/archive/releases/v0.2.8/EXECUTION.md)。先核对[候选输入](v0.2.8/inputs.json)和[题集锁定记录](v0.2.8/suite.json)，使用新的运行目录。质量和审计共用一个运行编号，扩展性能样本使用另一个编号。检索失败、构建与范围错误须查逐题记录，命令退出 0 不表示每道题都答对。

只将来源摘要与分组规则纳入版本管理。自动选取的新样本依赖指定私有库，完整题目、内部实体、评分与本地页面存放在忽略目录。使用 `scripts/review_baseline.py` 生成的页面含独立题，不得公开或当作未经曝光的新验收。P8 旧标注和弱建议的单列分析见审计阶段。旧一次性验收保持冻结。

## v0.2.7 资产使用索引

当前双库绑定与测试结论见[本地验证记录](../docs/archive/releases/v0.2.7/EXECUTION.md)。下面各阶段的命令、默认 profile、门禁和成绩只描述当时配置。现行服务使用 `config/rag/hybrid-serving.toml`，历史实验配置不得直接替换它。

| 用途 | 资产与使用限制 |
|---|---|
| 可重放开发与回归 | `p1/dev.jsonl` 96 行、`p2_5/dev.jsonl` 16 行、`p8/p3-fuzzy-dev.jsonl` 15 行及 P10 工程案例。行数未经跨集去重，不能相加当作独立题数。历史固定 100 题须复核选题与评分脚本 |
| 已曝光的验收与挑战 | v0.2.3 两库各 10 题与 `p2_5/self-authored-challenge.jsonl` 分列。后续可作回归参考，不计入新独立验收 |
| 一次性冻结输入 | P1、P2、P2.1、P3 的 acceptance 留在原目录，与 manifest 和原始报告一起保留。P2.2–P2.5 按各自协议核对外部封存条件，不补造、不为日常回归重开门禁 |
| 旧实验 | P2、P2.1 dev 各 32 行，P2.2–P2.5 计划、向量与运行时依赖按阶段查找。P3 dev 6 行涉及问答，不能折算为检索成绩或真实模型通过率 |
| 退役与未验收 | [旧公开演示已退役](../docs/archive/DEMO-RETIREMENT.md)，合成 fixtures 仅用于测试。真实回答质量、当前双库独立成绩与性能基线仍未验收 |

### 如何判断旧测试失败

先看首个失败读取点。P2.1 的 `tests/rag/retrieval/test_p21_admission.py` 同时含合成用例和通过 `ReadOnlyRepository.open_manifest` 打开 `artifacts/rag/p1-4529453fc01e697b/build-manifest.json` 的用例。缺文件只说明依赖该读取的路径无法验收。保留全量测试的非零退出码，不整文件跳过。恢复时需要原构建和匹配的数据库、侧车与阶段报告，核对摘要后再重跑。

调整路径前用 `git grep -n -E '4529453fc01e697b|P3-FINAL|p2-[1-5]-hybrid|DESIGN.md|EXECUTION.md' -- src scripts tests evals` 查调用方。特别注意 `p21_benchmark.py`、`p25_repair.py`、`final_audit.py` 和[固定路径清单](../docs/archive/README.md#因程序引用保留原位的历史文件)。历史结论与文件哈希原样保存。

## v0.2.3 扩大验收

[独立样本](v0.2.3/acceptance.jsonl)包含原版和法魂各 10 题，覆盖名称、口语、获取线索、同名和无匹配。正例使用下方的必需、可接受和排除项口径，另看首个相关排名。歧义题核对独立选项是否齐全，空结果题核对有无误召。获取线索的证据还需在实体详情中核对。固定 100 题来自原有 P1 与 P2.5 开发集。两组结果分别记录。[候选交付记录](../docs/archive/releases/v0.2.3/EXECUTION.md#检索与网页验收)

## P10 当前评测边界

P10工程回归与本页旧阶段的冻结验收分别记录，不能用历史确定性Provider的通过率替代真实模型质量。当前开发反馈来自已曝光会话，未形成独立保留集，`independent_evaluation=incomplete`；P6职责整理只重放`evals/p1/dev.jsonl`和既有P10工程案例，不重跑旧一次性acceptance。

`benchmark-answer-live --plan <本地计划> --run-id <新ID>`默认零联网检查；显式execute需要完整计划、许可、凭据与预算。不可覆盖run保存源码/配置/提示/Bundle哈希、每次请求的费用预留和实际返回usage；失败与未知用量单列，resume不重发已有结果。`review-answer-run`要求人工检查全部answer及claims，审阅绑定哈希；支持率、引用率、完整答案率与未审核/失败分别计数。[完整命令](../docs/archive/changes/p10-player-quality-upgrade/P5-MODEL.md)及[总验收边界](../docs/archive/changes/p10-player-quality-upgrade/P6-AUDIT.md)。

本地原问、证据、答案和审阅在Git忽略的`artifacts/rag/p10/`，不作为公共数据提交。本轮真实模型请求仍为0；准备计划、离线替身或模型辅助分析均不算人工语义通过。

## P1 黄金集

`evals/p1/dev.jsonl` 与 `evals/p1/acceptance.jsonl` 是 P1 的人工黄金集。每行独立符合 `schemas/rag/golden-set.schema.json`，不包含完整游戏文本。

## 划分与冻结

- 八个 `primary_stratum` 互斥计数，每层 20 条：开发集 12 条、验收集 8 条，总计 160 条。
- `equivalence_group` 表示同一问题的等价改写；同组不得跨开发集和验收集。查询规范化后也不得跨集合重复。
- 验收文件的字节级 SHA-256、记录数和各层计数保存在 `evals/p1/manifest.json`，测试会阻止未同步审核的修改。
- 开发集可用于实现与调参；验收集只用于阶段门禁，不得据其结果反向调参。

## 标注语义

- `required_entity_ids`：必须召回，作为 Recall@K 分母。
- `acceptable_entity_ids`：允许作为相关结果，仅计入 Precision@K 与 MRR。
- `forbidden_entity_ids`：出现即记录边界错误，不与相关集合重叠。
- 没有正例的 `empty` 查询不计 Recall、Precision 或 MRR，只统计业务状态正确率。
- 每条结果的证据要求独立描述；黄金集不固定未来 AI 答案措辞。

Recall@K 以必需 ID 为分母；Precision@K 以固定 K 为分母；MRR 使用首个必需或可接受 ID 的排名。指标必须先逐查询计算，再进行 macro 平均。

旧 `scripts/search_p0_knowledge.py` 的首轮行为参照保存在 `evals/p1/legacy-baseline.json`：名称 Recall@5 为 1.0，但综合 Recall@20 约为 0.474、状态准确率约为 0.476，并有 1 个禁止结果命中。该报告标记为 `legacy_behavior_reference` 且 `gate_eligible=false`，不能作为新应用已实现或达到门禁的证据。

## P2 预登记语义长尾集

`evals/p2/dev.jsonl` 与 `evals/p2/acceptance.jsonl` 共 48 条语义长尾查询，按八个既有业务分层各 6 条，开发集/验收集分别为 4/2 条。P2 schema 额外记录挑战类型；验收集冻结、与 P1 验收集只读绑定，哈希和分布见 `evals/p2/manifest.json`。

`evals/p2/experiment-plan.yaml` 使用 JSON 语法（也是 YAML 1.2 的合法子集），因此可在不新增依赖的情况下由 schema 校验。计划固定最多 3 个候选、CPU/float32 编码、RRF 参数空间、质量增益/不可回归门槛、资源预算和停止规则；模型权重不进入仓库。

P2-T2 的开发集对比报告写入 `artifacts/rag/{build_id}/reports/embedding-benchmark.json`，文档向量缓存写入同一 build 下的 `embedding-cache/{candidate_id}/`，两者均为可删除派生产物。可选 benchmark 依赖使用 CPU-only PyTorch 源；模型权重应放在仓库外，例如 `D:\Tools\elden-rag\models`。复现命令为：

`uv run --group benchmark python -m elden_rag.evaluation.vector_benchmark --build p1-4529453fc01e697b --model-cache-dir D:\Tools\elden-rag\models`

该命令只读取 P2 dev 32 条查询；`--refresh-cache` 可强制重新编码文档，验收集不会被读取。

P2-T3 使用 T2 选定候选的文档缓存构建可删除的 Qdrant Local 派生索引。模型权重和 uv 缓存继续放在 `D:\Tools`，不会写入仓库或 C 盘：

```powershell
$env:ELDEN_RAG_MODEL_CACHE = 'D:\Tools\elden-rag\models'
$env:UV_CACHE_DIR = 'D:\Tools\uv-cache'
uv sync --group vector
uv run --group vector python -c "from elden_rag.storage import build_vector_index_from_repository; r = build_vector_index_from_repository(build_id='p1-4529453fc01e697b'); print(r.manifest_path, r.point_count, r.dimension)"
```

索引清单位于 `artifacts/rag/{build_id}/vector-manifest.json`，单通道 dev 对账报告位于 `artifacts/rag/{build_id}/reports/vector-store-benchmark.json`。T3 只读取 P2 dev，P2 acceptance 仍保持冻结且未被使用；索引 payload 不保存原文，只保存实体类型、内容范围、stat context、Evidence ID 和公开标记。

## P2-T4 Hybrid 门禁

Hybrid 评测只在 P2 dev 上选择候选；当前锁定 `rrf-fetch-20-k-100`（RRF、`fetch_k=20`、`rrf_k=100`、BM25/vector 权重 1:1、向量召回 `200`）。验收集只在候选锁定后运行一次，不能据验收结果继续调参：

```powershell
$env:ELDEN_RAG_MODEL_CACHE = 'D:\Tools\elden-rag\models'
$env:UV_CACHE_DIR = 'D:\Tools\uv-cache'
uv run --group benchmark --group vector elden-rag benchmark-hybrid --split dev --model-cache-dir D:\Tools\elden-rag\models
uv run --group benchmark --group vector elden-rag benchmark-hybrid --split acceptance --selection-report artifacts\rag\p1-4529453fc01e697b\reports\p2-hybrid-dev.json --model-cache-dir D:\Tools\elden-rag\models
```

报告分别写入 `artifacts/rag/p1-4529453fc01e697b/reports/p2-hybrid-dev.json` 和 `p2-hybrid.json`。acceptance 命令会在模型或查询执行前创建独占收据，并在报告或收据已存在时拒绝再次运行。原始 acceptance 报告曾把 16 条 P2 与 64 条 P1 不可回归查询合并汇总；现已直接依据同次运行保存的逐查询记录修正，没有重跑 acceptance。纯 P2 baseline/Hybrid 实体排序 MRR 分别为 `0.681548`/`0.801786`（增益 `+0.120238`），Recall@20 增益为 0，p95 约 `514.02 ms`。后续离线证据审计发现 Hybrid 丢失部分结构化证据，因此实体排序增益不能单独代表完整质量通过；`config/rag/hybrid.toml` 保持 `enabled = false`，正式 profile 为 P1。不要重复运行 acceptance 来调参。

## P2-T5 阶段冻结

P2-T5 不重新执行 acceptance。先用保存的逐查询 ID 和只读 SQLite 运行证据契约审计，再冻结审计后的结论：

```powershell
$env:UV_CACHE_DIR = "D:\Tools\uv-cache"
uv run elden-rag audit-p2-evidence --project-root D:\AIdeas\elderring --output-root D:\AIdeas\elderring\artifacts\rag
uv run elden-rag freeze-p2 --project-root D:\AIdeas\elderring --output-root D:\AIdeas\elderring\artifacts\rag
```

离线审计不会加载模型、执行检索或重跑 acceptance，并以不可覆盖的 `p2-evidence-audit-v2.json` 保存证据类型、最少数量、来源、实体归属和指定关系检查。现有 14 条正例中，11 条位于 rank 1、2 条正确候选在 Top20 但排序靠后、1 条漏召回。由于 Hybrid 同时未通过证据、边界、状态和 Qdrant Local 延迟门禁，Reranker 前置条件不成立；因此没有比较或下载 Reranker 模型。`p2-final-audited-v3.json` 记录纠正后的门禁结论，`p2-manifest-audited-v3.json` 冻结更完整的代码、配置、依赖、schema、测试、数据、模型 revision、索引和评测报告哈希；二者均禁止被不同内容覆盖，正式 profile 保持 P1。原有版本均作为历史产物保留不动。

## P2.1 结构化证据感知 Hybrid 准入

P2.1 使用独立冻结的 `evals/p2_1/` 协议：32 条 dev、16 条 acceptance，八个分层各为 4/2；运行时采用 P1 protected incremental admission、严格 Evidence Hydrator，并对比 NumPy mmap sidecar 与扁平 payload Qdrant。旧 P2 acceptance 只保留为只读 hash，不能作为 P2.1 查询或调参输入。

P2.1 dev 的复现命令如下；模型权重放在仓库外的 `D:\Tools\elden-rag\models`：

```powershell
$env:ELDEN_RAG_MODEL_CACHE = 'D:\Tools\elden-rag\models'
uv run --group benchmark --group vector elden-rag benchmark-hybrid-p2-1 --split dev `
  --numpy-manifest artifacts\rag\p1-4529453fc01e697b\p2_1\numpy_mmap_sidecar\vector-manifest.json `
  --qdrant-manifest artifacts\rag\p1-4529453fc01e697b\p2_1\qdrant_flat_payload\vector-manifest.json `
  --model-cache-dir D:\Tools\elden-rag\models
```

本次同机 dev 对比已经完成并写入 `artifacts/rag/p1-4529453fc01e697b/reports/p2_1-dev.json`：24 个候选均运行成功，但 `eligible_count=0`、没有锁定方案。NumPy 完整查询 p95 约为 `314.99–421.44 ms`，扁平 Qdrant 约为 `482.64–638.09 ms`，都超过 `138.42 ms` 硬门禁；候选质量的主要剩余问题是 1 条地点正例未进入 Top20 和 2 个禁止结果命中。故正式 `config/rag/hybrid.toml` 继续关闭，P2.1 acceptance 没有被读取、执行或写入收据。没有合格 dev 选择时不要强行运行 acceptance；需要继续优化时应创建新的协议版本。

开发门禁失败时使用只读结案命令冻结“保持 P1”的原子结论；它只校验当前 dev 报告、冻结 build、两种后端 manifest 和正式配置，不读取 acceptance、不加载模型、不执行检索：

```powershell
uv run elden-rag freeze-p2-1 --project-root D:\AIdeas\elderring --output-root D:\AIdeas\elderring\artifacts\rag
```

该命令生成不可覆盖的 `artifacts/rag/p1-4529453fc01e697b/reports/p2_1-final.json` 与 `artifacts/rag/p1-4529453fc01e697b/p2_1/p2_1-final-manifest.json`；若没有合格 dev 选择，不得绕过该门禁运行 acceptance。

## P2.2 Hybrid 准入修复

P2.2 使用独立的 `evals/p2_2/` 协议。公开开发输入只读引用 `evals/p2_1/dev.jsonl` 的 32 条记录；工作区只保存 P2.2 schema、计划、分层数量和 SHA-256。真实 P2.2 acceptance 为工作区外的 sealed 输入，仓库不保存路径、内容或 SHA，常规测试只使用 `tests/fixtures/p2_2_synthetic_acceptance.jsonl`。

P2.2 只允许版本化 NumPy mmap sidecar 作为正式候选，使用 `hard_anchor → competitive RRF → weak` 分层，严格批量证据补全和至少 5 个独立进程 cold 门禁。配置 [`config/rag/hybrid-p2_2.toml`](../config/rag/hybrid-p2_2.toml) 默认关闭；`config/rag/hybrid.toml` 是正式 P1 profile，未通过完整门禁前不得修改。

公开 dev-only 命令如下：

```powershell
uv run elden-rag build-vector-p2-2
uv run elden-rag benchmark-hybrid-p2-2 --split dev `
  --vector-manifest artifacts\rag\p1-4529453fc01e697b\p2_2\numpy_mmap_sidecar\vector-manifest.json `
  --model-cache-dir D:\Tools\elden-rag\models
uv run elden-rag freeze-p2-2
```

匹配 manifest 位于 `artifacts/rag/p1-4529453fc01e697b/p2_2/numpy_mmap_sidecar/vector-manifest.json`，SHA-256 为 `4bcf63247591214c07085f70cfd1c82793c994c56cfdb66a4ae1ec76f58307eb`，包含 13,988 个 512 维点并绑定 `p2_2-filter-index-v1`。最新真实 dev 报告为 `reports/p2_2-dev-4bcf6324-r2.json`：9 个注册组合折叠为 3 个候选，Macro MRR 增益 `+0.19325`、Recall@20 增益 `+0.11111`，状态、forbidden 和边界检查通过；但每个候选都有 2 条证据契约失败，warm p95 为 `159.98–188.01 ms`，cold 最差为 `7.41–7.44 s`，均超过门槛，因此 `eligible_count=0`。结论已冻结到带 `4bcf6324-r2` 后缀的 final report/manifest，未读取 acceptance，正式 profile 保持 P1。

只有在 dev 锁定唯一候选并由独立保管方提供外部 sealed metadata 后，才允许执行一次 acceptance。命令必须显式提供外部文件、其 SHA-256、P2.2 schema SHA-256、记录数、dev selection 和匹配的 NumPy manifest；缺少任一项、已有 receipt/输出或候选未锁定都会在模型加载和查询前拒绝：

```powershell
uv run elden-rag benchmark-hybrid-p2-2 --split acceptance `
  --selection-report artifacts\rag\p1-4529453fc01e697b\reports\p2_2-dev-4bcf6324-r2.json `
  --acceptance-path <external-sealed-acceptance.jsonl> `
  --acceptance-sha256 <64-hex-sha256> `
  --acceptance-schema-sha256 <p2_2-golden-set-schema-sha256> `
  --acceptance-records 16 `
  --vector-manifest <matching-p2_2-vector-manifest.json> `
  --model-cache-dir D:\Tools\elden-rag\models
```

acceptance 不用于调参；成功才原子启用 Hybrid，失败或缺失继续保持 P1。协议、实现和执行结论见 [`docs/changes/p2-2-hybrid-recovery/DESIGN.md`](../docs/changes/p2-2-hybrid-recovery/DESIGN.md) 与 [`EXECUTION.md`](../docs/changes/p2-2-hybrid-recovery/EXECUTION.md)。

## P2.4 Hybrid warm 路径

P2.4 只针对 P2.3 已定位的 warm 尾延迟，唯一候选是让 Evidence Hydrator 与最终响应投影共享本请求内的只读证据行；不改变模型、向量 sidecar、融合参数或公开 dev。计划和绑定见 [`evals/p2_4/experiment-plan.yaml`](p2_4/experiment-plan.yaml) 与 [`manifest.json`](p2_4/manifest.json)，配置 [`config/rag/hybrid-p2_4.toml`](../config/rag/hybrid-p2_4.toml) 默认关闭。

```powershell
uv run elden-rag probe-hybrid-p2-4 `
  --runtime-manifest <external-p2_3-onnx-runtime-manifest.json> `
  --model-cache-dir D:\Tools\elden-rag\models
uv run elden-rag benchmark-hybrid-p2-4 `
  --f1-report artifacts\rag\p1-4529453fc01e697b\reports\p2_4-f1.json `
  --runtime-manifest <external-p2_3-onnx-runtime-manifest.json> `
  --model-cache-dir D:\Tools\elden-rag\models
uv run elden-rag benchmark-hybrid-p2-4-performance `
  --dev-report artifacts\rag\p1-4529453fc01e697b\reports\p2_4-dev.json `
  --runtime-manifest <external-p2_3-onnx-runtime-manifest.json> `
  --model-cache-dir D:\Tools\elden-rag\models
```

F1/F3/F4 报告只在输出不存在时创建；当前没有外部 runtime，因此尚未运行真实门禁。P2.4 acceptance 仍是工作区外 sealed 输入，未创建、未读取、未执行；正式 profile 保持 P1。详细执行台账见 [`docs/changes/p2-4-hybrid-warm-path/EXECUTION.md`](../docs/changes/p2-4-hybrid-warm-path/EXECUTION.md)。

## P8-P3 有界模糊名称检索门禁

`evals/p8/p3-fuzzy-dev.jsonl` 是仅供开发的 15 条小型集，分别覆盖精确名称、单/双编辑拼写错误和负例；它不引用或读取任何 acceptance 输入。`evals/p8/p3-fuzzy-gates.toml` 固定命中率、误报、候选截断、去重和同机冷/热延迟门槛，并以 P1 `exact_name_alias` 开发分层作为精确检索不可回归检查。

```powershell
uv run elden-rag benchmark-fuzzy --report artifacts/rag/p3-fuzzy-gate.json
```

门禁报告记录 build、数据集、配置哈希、机器信息、逐查询结果和全部阈值检查；命令在全部门槛通过时返回 0，质量或延迟门槛失败时返回 1，输入/配置错误时返回 2。

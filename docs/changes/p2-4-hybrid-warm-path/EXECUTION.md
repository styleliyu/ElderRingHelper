# P2.4 Hybrid warm 路径优化执行台账

- 执行状态：F1/F3/F4 已通过；所有者授权的非独立控制验收失败，独立 F5 仍未执行
- 设计文档：`DESIGN.md`
- 正式 profile：P1（未改变）
- acceptance：独立 sealed F5 未创建、未读取、未执行；另有明确标记为非独立的本地控制 receipt/report
- 最后更新：2026-09-15

## 已完成

- 在 `SearchService` 增加可关闭的 `perf_counter()` 分阶段计时：planner、P1 召回、vector、fusion、hydration、folding/pagination、projection 和 total，并记录未归因差额。
- `EvidenceHydrator` 返回本请求已加载的只读 `evidence_rows_by_id`；最终投影复用该映射，缺失项才回到仓储读取。
- 保留最终证据的实体归属与 public 可发布性检查；计时关闭时不向普通响应写入详细计时字段。
- 新增固定关闭的 [`hybrid-p2_4.toml`](../../../config/rag/hybrid-p2_4.toml)、P2.4 计划、manifest、报告 schema 和 `p24_warm_path` 评估模块。
- 评估入口覆盖 F1 诊断、F3 单候选 32 条 dev 等价/质量门禁，以及固定三 warm / 五 cold 独立进程 F4 门禁；所有报告均拒绝覆盖，且不实现工作区内 acceptance 执行。
- CLI 新增 `probe-hybrid-p2-4`、`benchmark-hybrid-p2-4` 和 `benchmark-hybrid-p2-4-performance`。
- 修复 P2.4 评测器把未附加边界统计的原始搜索行用于逐字段等价比较的问题；评测后的边界字段与请求计时现在合并为同一份逐查询记录。

## 门禁结果

- F1：通过。两条历史最慢查询的重复证据读取节省分别为 `20.391 ms` 和 `19.416 ms`，均值 `19.903 ms`，超过预登记的 `10 ms` H1 门槛；质量、状态、边界和计时完整性同时通过。
- F3：通过并锁定唯一候选。32 条 dev 与冻结 P2.3 候选逐字段等价，差异数为 `0`；Macro MRR 为 `0.86744`、增益 `+0.15621`，Recall@20 为 `1.0`、增益 `+0.07407`，证据合规和状态准确率均为 `1.0`，forbidden/boundary 均为 `0`。
- F4：通过。三个独立 warm 进程 p95 分别为 `122.925/120.281/122.758 ms`，最差 `122.925 ms <= 138.42 ms`；五个独立 cold 进程分别为 `1496.999/1485.837/1493.620/1490.010/1484.223 ms`，最差 `1496.999 ms <= 2000 ms`；峰值 RAM `0.2471 GiB`，工作盘 `1.1601 GiB`。
- F5：未执行。依照设计边界，尚未创建、读取或执行由独立保管方提供的真实 P2.4 acceptance，也没有独立 F5 receipt；正式 profile 仍为 P1。

## 2026-09-15 所有者授权的非独立控制验收

项目所有者要求由当前执行方自行设置 acceptance。由于生成/选择验收输入与运行候选由同一方完成，该运行不满足冻结协议的独立保管要求，不能记为 F5，也不能授权启用正式 Hybrid。为避免混淆，执行器、receipt 和报告均固定标记 `non_independent_owner_authorized_control` 与 `independent_sealed_f5=false`，并禁止修改正式配置。

- 控制集：把此前已冻结、P2.4 未执行过的 16 条 `P2.1 acceptance` 复制到工作区外；查询文本不与 P2.4 dev 重复，但部分目标实体重叠，因此只作为泛化控制，不冒充新盲集。
- 外部副本 SHA-256：`a6f3fd45b198c74443b9d328ceb15e354faab5aaf1fa9699df53b0feeb6e8a3d`；schema SHA-256：`06e60b7a0d462d17517980a236fb14b8342177572ef10eee2043008dace5bacb`；记录数 `16`。
- 执行顺序：先以独占创建写入 receipt，再校验并读取外部副本；receipt/report 已存在时执行器拒绝重跑。
- 结果：失败。相对 P1，控制集 Macro MRR 从 `0.61973` 提升到 `0.83163`（`+0.21190`），Recall@20 从 `0.85714` 提升到 `0.92857`（`+0.07143`），但有 2 条证据契约失败和 1 条关系边界错误。
- 失败样本：`p2_1-acceptance-location-01` 未召回 `er:place:640016`；`p2_1-acceptance-relation-01` 虽召回关系两端点，但未提供要求的 `rel:blaidd:serves:ranni` 确认关系证据。
- P1 非回归失败：Hybrid 在 64 条冻结 P1 acceptance 上的 MRR 从 `0.97175` 降至 `0.92114`，Recall@20 从 `0.98305` 降至 `0.96610`；4 条样本发生排序或召回回归，其中 `p1-acceptance-theme-20` 完全漏召回目标。
- 本地 receipt SHA-256：`cfb628c74556619d6c5a181f1755b9ee23b84b4e4a1174c763a2758489c866dc`；本地报告 SHA-256：`823cb85b42be8b3fa218d12b1fab94a10cc51928330afb7116e9385800a524f5`。二者位于忽略的 `artifacts/rag/`，不会进入 Git。

结论：即使不考虑独立性缺失，这次控制门禁也不支持启用 Hybrid。不得针对这些失败样本继续调参后重跑同一控制集；如需继续正式 F5，仍须由独立保管方提供此前未暴露的 P2.4 专属 sealed 输入，并使用单独的独立 F5 receipt。

权威报告：

- `artifacts/rag/p1-4529453fc01e697b/reports/p2_4-f1-r3.json`，SHA-256 `b5cc2f890279a22a96da7129503d2d178241cb25b193db585f727762d67362f0`。
- `artifacts/rag/p1-4529453fc01e697b/reports/p2_4-dev-r2.json`，SHA-256 `f28782e29ead1919803a592552a20d459894cdb0aea4bfa794cffe8eb85761c6`。
- `artifacts/rag/p1-4529453fc01e697b/reports/p2_4-performance-r2.json`，SHA-256 `6037fdd6afcc674cd00aafbb5625e069c791fc4f9c4a514107a72df5c5cce914`。

首轮 `p2_4-dev.json` 因评测器未把 `boundaries` 合并进等价比较行而产生 32 条假差异；修复后保留原文件、不覆盖，并以版本化 `dev-r2` 取代。修复后的第一次 F1 `f1-r2` 又暴露 `per_query` 未同步计时字段的合并缺陷，同样保留审计；最终由新增回归测试覆盖并生成 `f1-r3`。这些修正没有改变检索参数、候选结果或 Evidence 语义。

## 冻结绑定

- P2.4 只引用 `evals/p2_1/dev.jsonl` 的 32 条公开 dev。
- 固定参数为 `rrf_k=60`、`fetch_k=20`、`vector_search_k=200`、`output_k=20`；配置保持 `enabled=false`。
- warm 门槛固定为 `138.42 ms`，cold 首结果门槛固定为 `2000 ms`，RAM/工作盘门槛固定为 `8/6 GiB`。
- P2.3 的 `no_candidate` 报告、P2.2 NumPy vector manifest 和外部 ONNX runtime 元数据均在计划中绑定；P2.3/P2.2 文件不被覆盖。

## 验证记录

已运行：

```powershell
uv run python -m compileall -q src tests/rag
uv run pytest tests/rag/retrieval/test_p21_admission.py tests/rag/retrieval/test_p22_admission.py tests/rag/interfaces/test_search_interfaces.py tests/rag/retrieval/test_hybrid.py -q
uv run pytest tests/rag/evaluation/test_p24_protocol.py -q  # 9 P2.4 protocol tests
uv run elden-rag --help
```

外部 ONNX runtime manifest SHA-256 已核对为计划冻结值 `de6d6b08afdbef2ffa592a59e48efd385d3fd16450539f00532df568bd427a59`。真实 F1/F3/F4 已按顺序执行，F4 未使用注入样本或追加测量。所有者授权的非独立控制验收已失败；独立 F5 仍需独立保管方提供未暴露输入，且即使其通过，也必须先单独审查本次控制验收暴露的 P1 非回归风险，不能自动切换配置。

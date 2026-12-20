# v0.2.11 本地发布报告与交付 · 2026-12-20

**报告已在本地交付，未发布。** [指标页](../../../METRICS.md)给出本次验证与沿用成绩，[本版固定摘要](REPORT.json)保留分母、分组、运行提交、依赖锁与输入文件摘要。公开摘要不含逐题答卷。未创建标签、推送、部署、切换数据或清理文件。

## 版本差异与状态

| 版本 | 范围 | 可核验结论 |
|---|---|---|
| v0.2.6 | 生产历史 | [2026-11-28 的交付记录](../../../project/CURRENT-STATE.md)对应 79e7af5。本次未访问站点、服务器或远端仓库，当前运行版本未知 |
| [v0.2.7](../v0.2.7/EXECUTION.md) | 版本治理、双语与数据绑定 | 保留 Gemini 双语、索引与 HTTP 改动。英文详情仍有中文地点和正文 |
| [v0.2.8](../v0.2.8/EXECUTION.md) | 2026-12-19 优化前基线 | 固定双库、题集与评分。性能取 fe777e7、4c57e39 |
| [v0.2.9](../v0.2.9/EXECUTION.md) | 2026-12-19 性能优化 | 预建纠错、映射读取与证据处理。HTTP 对照取 ef5ca26。实际私有部署包是否配齐预建文件未知 |
| [v0.2.10](../v0.2.10/EXECUTION.md) | 2026-12-20 本地回归 | 266d39b 质量和控制计时，dce8ad3 首次独立答卷，ebce7e6 汇总和 HTTP。原始对照、失配与缺件验证仍见该版 |
| v0.2.11 | 基线 7b903f3，候选 59e5474，报告工具和快照 5c5603f | 本次重跑 570 + 309 个场景，完整业务响应与 v0.2.10 一致。无新增调参、独立验收或性能计时 |

本版检索服务、配置、前端实现与数据未变。核对 266d39b 至 59e5474 的 src、config、schemas、web、pyproject.toml 和 uv.lock，差异限产品版本及两个锁文件的自身版本。批次验证使用相同的[数据与模型锁](../../../../evals/v0.2.8/inputs.json)，包括原版 1.17.1、法魂 3.0.2.0、匹配检索与详情投影（schema 1 / 2）、向量与运行时摘要。检索模型 BAAI/bge-small-zh-v1.5，修订 7999e1d3359715c523056ef9478215996d62a620，512 维。配置见 [hybrid-serving](../../../../config/rag/hybrid-serving.toml)，RRF k=60，向量搜索 200，候选及输出深度 20。查询、分词、分块与证据实现可从候选提交追溯。预建两库各自绑定同库数据库。

## 工程验证

- 59e5474 验证 uv 锁、产品版本测试及 CLI 0.2.11。Web verify 完成类型检查、30 个测试文件共 209 项、生产构建和静态审计。没有进行生产部署。
- 候选完整 pytest 退出 1。1140 项中 1074 通过、43 失败、18 准备错误、5 跳过、1 条 Starlette 使用 AnyIO 旧别名的弃用警告。按测试类、名称、结果类型及缺件类别与 v0.2.10 XML 核对一致。缺 p1-4529453fc01e697b 导致 42 失败和 18 准备错误，缺 p9-questlines-p3-t3-check 导致 1 失败。跳过涉及符号链接、POSIX 权限和私有支线资料。未恢复或替换历史输入，无法判断恢复后的断言。
- 5c5603f 对报告工具新增 7 项定向测试，与版本测试一起 8/8 通过。与此前候选全量分列。再次运行生成器默认检查，页面与 JSON 均一致。私有文件的摘要只用于比对文件完整性。
- 已知误召、描述漏召、消歧缺项和类型标注过期保留在[待办](../../../project/BACKLOG.md)。结束工作集与页面 P95 的波动保留观察。不得用总体查名分数替代描述和拒识表现。部署包、线上性能、图标、手机、恢复与真实模型未验收。发现串库、构建错配或跨配置拼接时阻止发布。

## 本地复现

在仓库根目录执行。检查既有报告需要私有 artifacts/rag 下 REPORT.json 的 evidence 所列文件，含历史记录与本次 v0211 的 prepared、indexed、tests.xml 和 web.log。默认只读校验，缺文件、构建或计数不匹配、摘要变化会失败。首次生成时使用 --write，保留已存在的固定快照。公开仓库可直接查看摘要，不能单靠公开文件重建评测。

```powershell
uv lock --check
uv run --locked --group onnx elden-rag --version
uv run --locked --group onnx pytest -q tests/test_product_version.py tests/test_release_metrics.py
uv run --locked --group onnx python scripts/release_metrics.py
```

要重新验证候选，在干净工作树和匹配的私有输入上使用新目录。以下为示例。两组计数按请求统计，不将同题跨库和历次回放相加为独立题量。重新测量产生的计时、提交和 XML 摘要会变化，请与固定记录分开保存。

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
$env:PYTHONUTF8='1'
$env:ELDEN_RAG_BENCHMARK_ROOT='artifacts/rag/v029/pair'
uv run --locked --group onnx python scripts/compare_search_responses.py artifacts/rag/check211/prepared --reference artifacts/rag/v0210/prepared
uv run --locked --group onnx python scripts/regress_catalog.py artifacts/rag/check211/indexed --reference artifacts/rag/v0210/indexed
Remove-Item Env:ELDEN_RAG_BENCHMARK_ROOT
npm --prefix web run verify
uv run --locked --group onnx pytest -q --tb=short -rs --junitxml=artifacts/rag/check211/tests.xml
```

程序与报告含 AI 辅助实现。维护者确定需求、验收要求和授权范围。游戏、Mod、模型与开源依赖的归属见[项目介绍](../../../../README.md)。

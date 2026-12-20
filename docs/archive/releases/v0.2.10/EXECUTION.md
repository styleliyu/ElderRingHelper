# v0.2.10 双库质量与性能回归 · 2026-12-20

**本地检索回归通过，后端全量未通过，未发布。** 从 main 230881e 继续，保留 Gemini 修复与 v0.2.7 至 v0.2.9。只改版本、评测工具、测试和文档。按[预案](PLAN.md)与 [v0.2.8](../v0.2.8/EXECUTION.md) 比较，没有发现由提速引入的业务差异。虚构中文名称误召、描述漏召和翻译缺口仍影响使用。

## 证据与输入

下文目录相对本机 artifacts/rag。核验[输入锁](../../../../evals/v0.2.8/inputs.json)、模型、向量、配置和两库来源。原版 1.17.1 检索 p1-c56124491f827abd、详情 p5-6c254ba9d28df529，法魂 3.0.2.0 检索 p1-4c1ec3117d088b8b、详情 p5-3886f3fa905eb6cf。目录 3951 / 5754，内部实体 4565 / 10933，块与向量 20075 / 34242，悬空块关联均为零。法魂缺两个英文名。带预建文件的隔离目录各占 763090366 / 950678398 字节。未改候选库和默认指针。

| 受测提交 | 证据 |
|---|---|
| 266d39b | v0210a/quality、audit、cold 和 v0210/prepared、missing，版本、Web 验证 |
| 11903e6 | v0210/base028、plain、indexed，新增场景。旧包从 0946ae9 导出 src 和 config/rag，通过 PYTHONPATH 加载，run.json 中 HEAD 是运行工具的工作树，suite.json 另记实际包版本与源码摘要 |
| 2280f4a | v0210wide/cold、v0210/tests.xml，补充四项回退测试 |
| dce8ad3 | 新题与评分冻结，v0210/holdout/rows.json 一次作答 |
| ebce7e6 | 补汇总来源，校验原答卷与冻结题完全一致后生成 summary.json。v0210/after028 为曝光后旧源码回放，v0210wide/http 为本地 HTTP 与 Edge，v0210/swapped 为失配回退 |

## 质量

- 508 题按用途回放。开发 150 题首位全部命中，回归 234 题，原独立 124 题已曝光。后者仅跑 serving，其余另跑 no_auto、vector、bm25、p1。2044 行与 v028/quality 按顺序比较，只有 ms、stages、sub 不同，无请求失败、降级或范围错误。
- 上述 508 题加两库各 31 个控制与扩展场景，逐题对照 v029/control（0e24987，检索与优化前一致）。剔除四个计时字段后比较完整响应，包含正式顺序、弱建议、状态、构建、配置、证据与分页。预建、缺件分别 570/570 一致。
- [扩展锁](../../../../evals/v0.2.10/expanded.json)另覆盖 291 条不同查询、309 次调用。跳过旧标注目标、已有题名及非主形态，按固定摘要抽样。原版 17 类 134 个名称，中文和英文各 67，法魂 18 类 139 个名称，中文 70、英文 69，全部首位命中。另有 18 题两库共测，含职业、同名、人物、地点、口语、获取、关系、组合条件和空结果。预建、缺件、失配三组各 309/309 与 0946ae9 一致。
- 失配用本机 v0210/swap.py 在读取时传入另一库的真实索引路径，两次均因构建绑定不符被拒绝，events.json 留痕，原件未动。单测另覆盖配置、数据库摘要、记录数、空文件、截断、校验和与越界。错字“水鸟乱午”和 Bloodhound's Fng 在两库均只给建议。落雷和 Determination 均有战技和战灰。两库专属职业在对方库无结果。矛盾重量条件均澄清。虚构的中文航海罗盘两库均误召，英文虚构题均正确拒识。

| 样本 | 正例 | Hit@1 | MRR@20 | Recall@5 | Recall@20 | 正确拒识 |
|---|---:|---:|---:|---:|---:|---:|
| 回归原版 | 197 | 80.20% | 0.8405 | 88.66% | 89.17% | 16/21 |
| 回归法魂 | 14 | 78.57% | 0.8143 | 92.86% | 92.86% | 2/2 |
| 原独立回放 | 112 | 97.32% | 0.9777 | 98.21% | 98.21% | 11/12 |
| 新独立原版 | 66 | 96.97% | 0.9697 | 96.97% | 96.97% | 4/6 |
| 新独立法魂 | 74 | 97.30% | 0.9842 | 100% | 100% | 3/6 |

[新独立锁](../../../../evals/v0.2.10/holdout.json)在候选固定后提交。基于本机资料自动抽名并由 AI 编写描述与负例，过滤前述题目和标注目标，未用于调参，未经外部盲审。原版 40 中 32 英，法魂 44 中 36 英。沿用 v0.2.8 评分。首次写完答卷后汇总缺 source，保留原件，按实际分库顺序校验后只补汇总。旧源码随后同题复核，152 行仅计时不同。此批已曝光，不再作为新盲测。

- 新题查名 128/128 首位。描述 8/12 首位、10/12 前五。原版熔岩增伤和踢击踏地强化均返回空，法魂冻伤扣血和仆从分伤分别排第三、第二。12 道虚构名称误召 5 道，均为中文。各类分母较小，不能用总体命中率代替描述、拒识表现。
- 旧回归 23 道应空中 4 道误召、1 道澄清，9 道消歧仅 3 道集齐目标。法魂道谢泥颅混入问候泥颅。旧错字 7 题仍有一题角色类型过期，另 6 题均命中弱建议。保留原分母。
- 回归相关命中 192/192、新题 138/138 有证据与来源，其中 133 和 138 有可定位块。两库获取条件共 6 个目标、同形态装备配置 6 题共 120 个命中通过，审计文件与 v028/audit-final 对应两库文件及 labels.json 字节相同。未逐条人工验证语义支持。

## 性能

Windows、Python 3.11.9，保留文件缓存。三轮控制共 36 个独立进程、228 次请求。每次首查后复访五次，简称和减伤再闲置 15 秒。下表为 v0.2.8 → 本次中位数，单位 ms。部分采样与质量回放或 pytest 重叠，历史对照受机器负载影响。两版没有同日交替重测，不能把差距全部归因于代码。

| 场景 | 原版首查 | 法魂首查 | 原版复访 | 法魂复访 |
|---|---:|---:|---:|---:|
| 全名 | 44.5 → 33.2 | 233.7 → 99.0 | 7.0 → 4.1 | 66.3 → 4.1 |
| 简称 | 1121.9 → 103.3 | 3748.6 → 370.3 | 4.5 → 4.3 | 4.5 → 4.4 |
| 错字 | 1089.6 → 105.1 | 3734.6 → 366.7 | 4.5 → 4.6 | 4.8 → 4.6 |
| 坠落减伤 | 607.5 → 248.7 | 401.1 → 232.6 | 195.2 → 74.2 | 73.2 → 45.1 |
| 重量智力 | 541.2 → 207.5 | 701.4 → 392.9 | 176.2 → 73.9 | 349.9 → 153.1 |
| 发声道具 | 661.9 → 290.6 | 436.8 → 284.6 | 375.1 → 78.4 | 134.3 → 67.1 |

打开服务原版 755.5 → 760.5，法魂 874.5 → 881.0。闲置后简称分别 5.9、5.6，减伤 72.1、50.5。简称和错字首查均超过 30% 降幅目标，无控制项同时增加超过 10% 和 10 ms。减伤首查向量存储阶段原版 43.2 → 34.5，法魂 58.9 → 59.6，v0.2.9 法魂为 68.5。扩展另测 50 进程 300 次，每题仅一次首查。原版首查 P50 / P95 从 47 / 1124 到 38 / 245，法魂从 239 / 3946 到 108 / 412。两组 528 条记录的结果 ID、状态、总数及检索配置与基线一致。

回环双库启动约 1980 ms，预热 50 次，每档各 250 次，两库均分。构建、总数、状态与基线一致，无降级。

| 并发 | 原版 P50 / P95 ms | 法魂 P50 / P95 ms | 合计请求/秒 |
|---|---|---|---|
| 1 | 27 / 331 → 22 / 113 | 95 / 284 → 23 / 124 | 12.1 → 31.9 |
| 2 | 23 / 476 → 14 / 195 | 153 / 533 → 15 / 212 | 15.7 → 49.5 |

并发 2 结束时累计峰值工作集 1054 → 793 MiB，结束工作集 701 → 760 MiB，较 v0.2.9 的 758 MiB 接近。含映射页与同进程客户端，累计缺页 867434，无法据此判断硬换页或长期驻留。Edge 159.0.4402.72 英文桌面页三轮，操作到目标可见并等待两帧，33 次普通搜索 P50 / P95 为 34 / 216 ms，9 次切库为 31 / 97 ms。普通搜索 P95 高于上版 170 ms，低于优化前 325 ms，样本有限，浏览器补丁版本不同。

## 验证与复现

前端 verify 通过类型、209 测试、构建和静态审计。uv lock --check、CLI 版本、25 项定向测试通过。全量 pytest 为 1074 通过、43 失败、18 准备错误、5 跳过、1 警告。与 v029/tests.xml 按类、用例、结果和缺件对照完全一致。缺 p1-4529453fc01e697b 导致 42 失败和 18 准备错误，另 1 失败缺 p9-questlines-p3-t3-check。未替换历史输入。

干净工作树下使用全新运行名与目录。先运行 npm --prefix web run verify。默认依赖组缺 ONNX，首次 v0210/quality 中止，正式结果为 v0210a。导出旧源码时要同时提供 config/rag，首次 v0210/base 缺配置，正式结果为 base028。以下假设复用本机已核验的隔离副本与旧 control，PW 指向本机 Playwright 模块，Edge 可用。

```powershell
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:MKL_NUM_THREADS='1'
$env:PYTHONUTF8='1'
$env:ELDEN_RAG_BENCHMARK_ROOT='artifacts/rag/v029/pair'
uv sync --locked --group onnx
$py='.venv/Scripts/python.exe'
& $py -m elden_rag.evaluation.baseline quality check210
& $py -m elden_rag.evaluation.baseline audit check210
& $py -m elden_rag.evaluation.baseline cold check210 --rounds 3 --idle 15
& $py -m elden_rag.evaluation.baseline cold check210wide --expanded --rounds 1 --idle 0
& $py -m elden_rag.evaluation.baseline http check210wide --expanded --browser
& $py scripts/compare_search_responses.py artifacts/rag/check210/prepared --reference artifacts/rag/v029/control
& $py scripts/holdout_0210.py artifacts/rag/check210/exposed
Remove-Item Env:ELDEN_RAG_BENCHMARK_ROOT
& $py scripts/compare_search_responses.py artifacts/rag/check210/missing --reference artifacts/rag/v029/control
git archive --format=zip -o artifacts/rag/check210/old.zip 0946ae9 src config/rag
& $py -m zipfile -e artifacts/rag/check210/old.zip artifacts/rag/check210/old
$env:PYTHONPATH='artifacts/rag/check210/old/src'
& $py scripts/regress_catalog.py artifacts/rag/check210/base028
Remove-Item Env:PYTHONPATH
& $py scripts/regress_catalog.py artifacts/rag/check210/plain --reference artifacts/rag/check210/base028
$env:ELDEN_RAG_BENCHMARK_ROOT='artifacts/rag/v029/pair'
& $py scripts/regress_catalog.py artifacts/rag/check210/indexed --reference artifacts/rag/check210/base028
Remove-Item Env:ELDEN_RAG_BENCHMARK_ROOT
& $py -m pytest -q --tb=short -rs --junitxml=artifacts/rag/check210/tests.xml
```

未测生产、手机、匹配图标包、长时负载、付费问答与恢复。英文详情切换与缺译沿用 [v0.2.7 验证](../v0.2.7/EXECUTION.md)，本次浏览器覆盖搜索和切库。仅本地提交，无标签、推送、部署或数据激活。

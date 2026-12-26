# v0.2.7 本地验证记录 · 2026-12-19

本地 main 从 `92f61f0` 开始，受测源码 `b8f60fd`。保留 `c4ce76c`、`3428110`、`7b943af`，调整版本元数据、锁文件与一致性测试。后续 c31804e 仅修正测试替身。未创建标签、推送、部署或切换数据。需求与设计见该提交的 [PRD](../v0.2.11/PRD-v0.2.7-v0.2.11.md#v027-版本治理与历史整理) 和 [DESIGN](../v0.2.11/DESIGN-v0.2.7-v0.2.11.md)。

## 当前指标与适用范围

- 两库检索和详情均 ready，目录总数与上次交付一致。下表是本地实测。未运行当前版召回率、排序、独立验收或性能基线。
- [v0.2.3 旧成绩](../v0.2.3/EXECUTION.md)仅供定位。固定 100 题 Recall@5 和 @20 均为 100%，MRR 0.9395。另测两库合计 16 条新增正例，两个深度的宏平均召回率均为 87.5%。不可沿用为本版成绩。题集用途与冻结限制见[资产索引](../../../../evals/README.md)。
- [生产记录](../../../project/CURRENT-STATE.md#生产交付记录)最近确认 v0.2.6（79e7af5）。交接抽查的公网入口为 index-C1esjry8.js，本地重建为 index-B1uNzky7.js。四个构建 ID 与交接记录一致。本次未复查公网、服务器源码或部署包。

## 双库输入

本地 `artifacts/rag/v0.2.6-candidate/{eldenring,convergence}/` 各取 rag、detail 两个目录的 current-manifest.json。四份 SQLite 实际 SHA-256 均与各指针一致。详情 rag_baseline 和向量清单的数据库摘要均与同库检索清单一致。检索与详情 schema 分别为 1、2。

| 资料与详情版本 | 检索 | 详情 | POST /v1/catalog 空对象 total | 向量点数 |
|---|---|---|---:|---:|
| 原版 1.17.1 | p1-c56124491f827abd | p5-6c254ba9d28df529 | 3951 | 20075 |
| 法魂 convergence-3.0.2.0/regulation-11711000 | p1-4c1ec3117d088b8b | p5-3886f3fa905eb6cf | 5754 | 34242 |

两库 GET /v1/diagnostics 均为 hybrid、numpy_mmap_sidecar，法魂接口前缀为 `/datasets/convergence`。BGE-small-zh-v1.5 修订 `7999e1d3359715c523056ef9478215996d62a620`，512 维。未发现预建 fuzzy-index.bin。以下为输入文件 SHA-256，可用 Get-FileHash 复核。

| 文件 | 摘要 |
|---|---|
| config/rag/local-full.toml | 932a8f72917e655609bf2ed9bdc79bcb105b2f1c1c64bb2215caee858ec48317 |
| config/rag/hybrid-serving.toml | 8fab2fbd35587ac7069e72c760f279867b7e5dc828219e0f31439f2346300463 |
| 原版 rag 构建下 hybrid/vector-manifest.json | 82319c235c61290eecc7823bc70e2ac3c865785f5090ef209cac5923f1dffb87 |
| 法魂同名清单 | 1b564fdf7a59ae66fd6599be54dbd5a0d94cb6c65763cf826e3a2bfb36f13922 |
| 两清单 selection.runtime_manifest_path 指向的 ONNX 清单 | de6d6b08afdbef2ffa592a59e48efd385d3fd16450539f00532df568bd427a59 |

两库此次均未挂图标。候选目录不含配套图标清单，本机找到的旧 release 清单绑定 p1-0d775fe66c5c919f，不能复用。图标加载和含图端到端耗时未验收。

## Moonveil 双语复核

本地 Edge 打开构建后的 /ui/?lang=en，原版选择 Weapons，搜索 Moonveil 并点击同名结果，进入 er:weapon:9060000。标题、物品说明、战技名为英文。切换“中”并等待加载结束，同一实体显示名刀月隐及中文说明。对照 GET /v1/entries/{id}/detail 与 web/src/entry-detail/registry.ts 得到以下结果。

| 英文界面现象 | 对应数据 |
|---|---|
| Caelid 后仍显示中文地点，关联地点也为中文 | 英文分支优先读取 location，该值已是中文。关联 links.name 同样为中文。er:place:32070 的 name_en 有 Gael Tunnel |
| 关联地点的事件说明为中文 | links.note 只有中文，本次未找到对应英文字段，其他来源是否有译文未知 |
| Transient Moonlight 正文为中文 | 嵌套技能 description 只有中文。er:skill:1178 独立详情有 en 证据，仍需核对正文对应范围 |

因此至少地点和战技存在可供复核的关联英文资料。未发现前端忽略同一记录内现成英文字段的证据。保留当前展示和跳转，不新增请求或修改翻译策略。

## 验证命令与结论

| 检查 | 结果 |
|---|---|
| `uv lock --check`、`uv run --locked elden-rag --version` | 锁文件匹配，CLI 输出 elden-rag 0.2.7 |
| `npm --prefix web run verify` | 类型检查、30 个文件 209 项测试、生产构建和静态审计通过，静态违规 0 |
| `uv run --locked pytest tests/rag/retrieval/test_p21_admission.py -q --tb=short` | 20 通过，6 项打开原构建清单失败，未验证其后断言 |
| `uv run --locked pytest -q tests/rag/evaluation/test_fuzzy_benchmark.py tests/test_product_version.py` | c31804e 上 5 项通过。修复两项测试仍替换 cli 模块旧符号的问题，保留 3428110 的延迟导入和门禁退出码检查 |
| 后端分段核对 | 1110 项中 1044 通过、43 失败、18 个准备阶段错误、5 跳过。未取得一次连续全量运行的最终报告 |

全量命令 `uv run --locked pytest -q --tb=short` 在 b8f60fd 启动，会话中断前日志记录 864 项，其中 812 通过。71710ac 仅新增文档，使用 `uv run --locked pytest --collect-only -q` 按收集顺序将前 864 项中非通过的 52 项与其后 246 项写入本地 again.txt。首次补跑有两项测试替身错误。c31804e 上重跑以下命令，232 通过、43 失败、18 错误、5 跳过，退出码 1。分段合计只计前段 812 项通过和最终补跑，不重复累计定向测试。新环境或收集顺序改变时直接重跑全量。

```powershell
uv run --locked pytest -q -rs --tb=short --junitxml=artifacts/rag/v027-check/recheck.xml '@artifacts/rag/v027-check/again.txt'
```

- 按最终 XML 中首个报错分类，42 失败与 18 准备错误引用 `artifacts/rag/p1-4529453fc01e697b/`，涉及原 build-manifest.json、P1-T5 分块与链接输入、质量报告和 P1、P2.2、P2.3 报告。另 1 失败为 test_quest_detail.py 缺 `artifacts/rag/p9-questlines-p3-t3-check/`。这些路径未通过，无法推断恢复后断言结果。未改写冻结集、默认指针或历史报告。
- 3 项因符号链接权限跳过，1 项仅适用 POSIX，1 项缺私有基线与已审核投影。另有 Starlette 使用 AnyIO 旧别名的弃用警告。
- 本地忽略目录 `artifacts/rag/v027-check/` 保留 server.py、check.cjs、pytest.log、nodes.log、again.txt、recheck.xml 和前端日志。运行时显式打开候选根目录，使用 create_app 注册法魂，监听回环地址，验证后已停止。未测手机、全站翻译、真实模型和线上性能。
